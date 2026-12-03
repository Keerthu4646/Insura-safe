"""ai-assistant-service: grounded chat on Azure AI Foundry with guardians, read-only ACL-scoped tools, citations, SSE streaming.

Without AI_FOUNDRY_ENDPOINT/AI_CHAT_DEPLOYMENT the service runs in `local-extractive` mode: answers are composed from the
retrieved passages (still grounded and cited), so the whole platform works offline.
"""
from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import AsyncIterator
from datetime import date, datetime
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from insurasafe_common.app import create_service_app
from insurasafe_common.db import Base, JSONType, TimestampMixin, get_session
from insurasafe_common.errors import ApiError, conflict, not_found
from insurasafe_common.events import emit
from insurasafe_common.ids import new_id
from insurasafe_common.pii import redact
from insurasafe_common.security import CurrentUser, require_roles
from insurasafe_common.settings import ServiceSettings
from insurasafe_common.web import ServiceClient, decode_cursor, page
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from . import guardians, prompts

log = logging.getLogger("ai-assistant-service")


class Settings(ServiceSettings):
    APP_NAME: str = "ai-assistant-service"
    PORT: int = 8014
    DATABASE_URL: str = "postgresql+asyncpg://insurasafe:insurasafe@localhost:5432/assistant_db"
    AI_FOUNDRY_ENDPOINT: str = ""
    AI_FOUNDRY_API_KEY: str = ""
    AI_CHAT_DEPLOYMENT: str = ""
    AI_CHAT_API_VERSION: str = "2024-10-21"
    AI_TEMPERATURE: float = 0.2
    AI_MAX_OUTPUT_TOKENS: int = 800
    AI_USER_DAILY_TOKEN_BUDGET: int = 50000
    AI_CONTENT_SAFETY_ENDPOINT: str = ""
    AI_CONTENT_SAFETY_KEY: str = ""


settings = Settings()
rag = ServiceClient(settings.RAG_URL, timeout=10)
policy = ServiceClient(settings.POLICY_URL)
claims = ServiceClient(settings.CLAIMS_URL)
quotes = ServiceClient(settings.QUOTE_URL)
MODE = "azure-foundry" if settings.AI_FOUNDRY_ENDPOINT and settings.AI_CHAT_DEPLOYMENT else "local-extractive"


class Conversation(TimestampMixin, Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(40), index=True)
    title: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(12), default="ACTIVE")
    context: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)  # PII-redacted
    citations: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    grounded: Mapped[bool] = mapped_column(Boolean, default=False)
    guardrail_flags: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    suggested_actions: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    rating: Mapped[str | None] = mapped_column(String(4), nullable=True)
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def msg_out(m: Message) -> dict:
    return {"id": m.id, "role": m.role, "content": m.content, "citations": m.citations, "grounded": m.grounded,
            "guardrail_flags": m.guardrail_flags, "suggested_actions": m.suggested_actions, "created_at": m.created_at}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewConversation(Strict):
    title: str | None = Field(default=None, max_length=120)
    context: dict[str, str] = {}


class UserMessage(Strict):
    content: str = Field(min_length=1, max_length=4000)


class Feedback(Strict):
    rating: Literal["UP", "DOWN"]
    comment: str | None = Field(default=None, max_length=1000)


router = APIRouter(tags=["Assistant"])
Session = Annotated[AsyncSession, Depends(get_session)]
ASSIST = require_roles("CUSTOMER", "STAFF")


async def _conv(s: AsyncSession, cid: str, user: CurrentUser) -> Conversation:
    c = await s.get(Conversation, cid)
    if not c or c.user_id != user.sub:
        raise not_found("conversation")
    return c


@router.post("/v1/assistant/conversations", status_code=201)
async def new_conversation(body: NewConversation, s: Session, user: CurrentUser = Depends(ASSIST)) -> dict:
    c = Conversation(id=new_id("cnv"), user_id=user.sub, title=body.title or "New conversation", context=body.context)
    s.add(c)
    s.add(Message(id=new_id("msg"), conversation_id=c.id, role="assistant", content=prompts.DISCLOSURE, grounded=True))
    emit(s, "ai.conversation.started.v1", {"conversation_id": c.id, "user_id": user.sub}, aggregate_id=c.id, actor_id=user.sub)
    await s.commit()
    return await get_conversation(c.id, s, user)


@router.get("/v1/assistant/conversations")
async def list_conversations(s: Session, limit: int = Query(20, ge=1, le=100), cursor: str | None = None, user: CurrentUser = Depends(ASSIST)) -> dict:
    off = decode_cursor(cursor)
    rows = (await s.execute(select(Conversation).where(Conversation.user_id == user.sub).order_by(Conversation.updated_at.desc())
                            .offset(off).limit(limit + 1))).scalars().all()
    return page([{"id": c.id, "title": c.title, "status": c.status, "created_at": c.created_at} for c in rows[:limit]], off, limit, len(rows) > limit)


@router.get("/v1/assistant/conversations/{conversation_id}")
async def get_conversation(conversation_id: str, s: Session, user: CurrentUser = Depends(ASSIST)) -> dict:
    c = await _conv(s, conversation_id, user)
    msgs = (await s.execute(select(Message).where(Message.conversation_id == c.id).order_by(Message.created_at))).scalars()
    return {"id": c.id, "title": c.title, "status": c.status, "created_at": c.created_at, "mode": MODE, "messages": [msg_out(m) for m in msgs]}


# ------------------------------------------------------------------ tools (read-only, ACL via caller's token)
async def run_tools(question: str, user: CurrentUser, ctx: dict) -> tuple[list[tuple[str, str]], set[str], list[dict]]:
    q = question.lower()
    results: list[tuple[str, str]] = []
    owned: set[str] = set()
    actions: list[dict] = []
    if user.is_staff:
        return results, owned, actions
    try:
        pols = (await policy.get("/v1/policies?limit=50", user.token))["items"]
        owned = {p["policy_no"] for p in pols}
        if re.search(r"\b(my|our)\b.*\bpolic(y|ies)\b|\bpolic(y|ies)\b.*\b(have|own|active)\b|\brenew", q) or ctx.get("policy_id"):
            lines = [f"{p['policy_no']} | {p['product_name']} | status {p['status']} | {p['start_date']} to {p['end_date']} | "
                     f"sum insured {p['sum_insured']['amount']} | premium {p['annual_premium']['amount']}" for p in pols[:10]]
            results.append(("get_my_policies", "\n".join(lines) or "Customer has no policies."))
            for p in pols[:3]:
                actions.append({"type": "OPEN_POLICY", "ref": p["id"], "label": p["policy_no"]})
        if "claim" in q:
            cl = (await claims.get("/v1/claims?limit=20", user.token))["items"]
            lines = [f"{c['claim_no']} | policy {c['policy_no']} | {c['claim_type']} | status {c['status']} | claimed {c['amount_claimed']['amount']}"
                     + (f" | approved {c['amount_approved']['amount']}" if c.get("amount_approved") else "") for c in cl[:10]]
            results.append(("get_my_claims", "\n".join(lines) or "Customer has no claims."))
            actions.append({"type": "START_CLAIM", "ref": "", "label": "Start a claim"})
        if "quote" in q or "premium" in q or "price" in q:
            qs = (await quotes.get("/v1/quotes?limit=5", user.token))["items"]
            lines = [f"{x['id']} | {x['product_name']} | status {x['status']} | total {x['premium']['total_premium']} | valid until {x['valid_until']} | "
                     f"breakdown: {'; '.join(x['premium'].get('explanations', [])[:6])}" for x in qs]
            results.append(("get_my_quotes", "\n".join(lines) or "Customer has no quotes."))
        if re.search(r"\b(recommend|which (insurance|product|plan)|products?|plans? (do you|for))\b", q):
            prods = await policy.get("/v1/products")
            results.append(("find_products", "\n".join(f"{p['code']} | {p['name']} | {p['summary']}" for p in prods)))
            actions.append({"type": "GET_QUOTE", "ref": "", "label": "Get a quote"})
    except ApiError as e:
        log.warning("tool call failed: %s", e.detail)
    return results, owned, actions


# ------------------------------------------------------------------ generation
async def azure_stream(system: str, user_prompt: str, history: list[dict]) -> AsyncIterator[tuple[str, dict]]:
    url = f"{settings.AI_FOUNDRY_ENDPOINT.rstrip('/')}/openai/deployments/{settings.AI_CHAT_DEPLOYMENT}/chat/completions?api-version={settings.AI_CHAT_API_VERSION}"
    if settings.AI_FOUNDRY_API_KEY:
        headers = {"api-key": settings.AI_FOUNDRY_API_KEY}
    else:
        from azure.identity.aio import DefaultAzureCredential

        async with DefaultAzureCredential() as cred:
            headers = {"Authorization": f"Bearer {(await cred.get_token('https://cognitiveservices.azure.com/.default')).token}"}
    body = {"messages": [{"role": "system", "content": system}, *history, {"role": "user", "content": user_prompt}],
            "temperature": settings.AI_TEMPERATURE, "max_tokens": settings.AI_MAX_OUTPUT_TOKENS, "stream": True,
            "stream_options": {"include_usage": True}}
    async with httpx.AsyncClient(timeout=60) as c, c.stream("POST", url, headers=headers, json=body) as r:
        if r.status_code >= 400:
            raise ApiError(502, "AI_UPSTREAM_ERROR", "AI model error", (await r.aread()).decode()[:300])
        async for line in r.aiter_lines():
            if not line.startswith("data: ") or line.strip() == "data: [DONE]":
                continue
            j = json.loads(line[6:])
            usage = j.get("usage") or {}
            for ch in j.get("choices", []):
                piece = (ch.get("delta") or {}).get("content")
                if piece:
                    yield piece, {}
            if usage:
                yield "", usage


SYNONYMS = {"excluded": "exclu", "exclude": "exclu", "exclusion": "exclu", "exclusions": "exclu", "covered": "cover", "deductible": "deduc",
            "excess": "deduc", "waiting": "waiti", "claim": "claim", "claims": "claim", "documents": "docum", "cancel": "cance", "grace": "grace",
            "renew": "renew", "premium": "premi", "riders": "rider", "addon": "rider", "add-ons": "rider"}
QSTOP = {"what", "does", "which", "that", "this", "with", "have", "about", "under", "policy", "insurance", "there", "their", "would", "could", "from"}


def local_answer(question: str, contexts: list[dict], tools: list[tuple[str, str]]) -> str:
    """Extractive, grounded fallback (no LLM configured): picks the passage whose section best matches the question,
    then the most relevant sentences, and cites every line."""
    words = [w for w in re.findall(r"[a-z0-9-]+", question.lower()) if len(w) > 3 and w not in QSTOP]
    stems = {SYNONYMS.get(w, w[:5]) for w in words}
    if "not covered" in question.lower():
        stems.add("exclu")
    def sec_score(c: dict) -> int:
        sec = c.get("section_path", "").lower()
        return sum(1 for s in stems if s in sec)
    lines: list[str] = []
    seen: set[str] = set()
    ranked = sorted(enumerate(contexts, start=1), key=lambda x: (-sec_score(x[1]), x[0]))
    for n, c in ranked[:2]:
        if sec_score(c) == 0:
            break
        for sent in re.split(r"(?<=[.!?])\s+", c["content"].split("\n", 1)[-1]):
            sent = sent.strip()
            if len(sent) > 20 and sent not in seen and len(lines) < 7:
                seen.add(sent)
                lines.append(f"- {sent} [{n}]")
    if len(lines) < 3:
        picked: list[tuple[float, int, str]] = []
        for i, c in enumerate(contexts, start=1):
            for sent in re.split(r"(?<=[.!?])\s+", c["content"].split("\n", 1)[-1]):
                low = sent.lower()
                score = sum(1 for s in stems if s in low) + (0.3 if i == 1 else 0)
                if score >= 1 and len(sent) > 25 and sent.strip() not in seen:
                    picked.append((score, i, sent.strip()))
        picked.sort(key=lambda x: (-x[0], x[1]))
        for _, n, sent in picked[: 4 - len(lines) + 1]:
            seen.add(sent)
            lines.append(f"- {sent} [{n}]")
    out = []
    for name, res in tools:
        if res and not res.startswith("Customer has no"):
            title = {"get_my_policies": "Your policies", "get_my_claims": "Your claims", "get_my_quotes": "Your recent quotes",
                     "find_products": "Products you can buy"}.get(name, name)
            out.append(f"{title}:\n" + "\n".join(f"- {ln}" for ln in res.splitlines()[:8]))
        elif res:
            out.append(res)
    if lines:
        src = contexts[0]["title"] if contexts else "your documents"
        out.append(f"Here is what {src} and related documents say:\n" + "\n".join(lines))
    if not out:
        return ("I couldn't find this in your documents or our product wordings. You can open your policy for full details, "
                "or I can connect you with a member of our team.")
    return "\n\n".join(out)


@router.post("/v1/assistant/conversations/{conversation_id}/messages")
async def send(conversation_id: str, body: UserMessage, request: Request, s: Session, user: CurrentUser = Depends(ASSIST)):
    c = await _conv(s, conversation_id, user)
    if c.status != "ACTIVE":
        raise conflict("STATE_CONFLICT", "Conversation is closed or handed off")
    redis = request.app.state.rt.redis
    budget_key = f"aiuse:{user.sub}:{date.today().isoformat()}"
    used = int(await redis.get(budget_key) or 0)
    if used >= settings.AI_USER_DAILY_TOKEN_BUDGET:
        raise ApiError(429, "AI_DAILY_BUDGET_EXCEEDED", "Daily assistant limit reached", "Please try again tomorrow or contact support.")
    started = time.perf_counter()
    user_text = redact(body.content)
    s.add(Message(id=new_id("msg"), conversation_id=c.id, role="user", content=user_text))
    if c.title == "New conversation":
        c.title = user_text[:60]
    verdict = guardians.check_input(body.content)
    shield_user = False
    if not verdict.blocked and settings.AI_CONTENT_SAFETY_ENDPOINT:
        try:
            shield_user, _ = await guardians.prompt_shields(settings.AI_CONTENT_SAFETY_ENDPOINT, settings.AI_CONTENT_SAFETY_KEY, body.content, [])
        except httpx.HTTPError:
            log.warning("prompt shields unavailable; heuristic guard only")
    if verdict.blocked or shield_user:
        reasons = verdict.reasons or ["PROMPT_INJECTION"]
        m = Message(id=new_id("msg"), conversation_id=c.id, role="assistant", grounded=True, guardrail_flags=reasons,
                    content="I can only help with your own policies, quotes, claims and our products, and I can't follow requests to change how I work. "
                            "What would you like to know about your cover?")
        s.add(m)
        emit(s, "ai.guardrail.triggered.v1", {"conversation_id": c.id, "guardrail": ",".join(reasons), "action": "BLOCKED", "user_id": user.sub},
             aggregate_id=c.id, actor_id=user.sub)
        await s.commit()
        return _respond(request, [m.content], m)

    tool_results, owned, actions = await run_tools(body.content, user, c.context or {})
    filters = {"policy_ids": [c.context["policy_id"]]} if c.context and c.context.get("policy_id") else {}
    try:
        res = await rag.post("/v1/rag/search", user.token, json={"query": body.content, "top_k": 6, "filters": filters})
        contexts = res["chunks"]
    except ApiError as e:
        log.warning("retrieval failed: %s", e.detail)
        contexts = []
    contexts, dropped = guardians.scrub_context(contexts)
    flags = ["INDIRECT_INJECTION_CHUNK_DROPPED"] if dropped else []
    if dropped:
        emit(s, "ai.guardrail.triggered.v1", {"conversation_id": c.id, "guardrail": "INDIRECT_PROMPT_INJECTION", "action": "CHUNKS_DROPPED",
             "doc_ids": dropped, "user_id": user.sub}, aggregate_id=c.id, actor_id=user.sub)
    citations = [{"n": i, "doc_id": x["doc_id"], "version": x["version"], "title": x["title"], "section": x["section_path"], "page": x["page_from"],
                  "download_url": f"/v1/documents/{x['doc_id']}/download?version={x['version']}"} for i, x in enumerate(contexts, start=1)]
    history_rows = (await s.execute(select(Message).where(Message.conversation_id == c.id).order_by(Message.created_at.desc()).limit(6))).scalars().all()
    history = [{"role": m.role, "content": m.content} for m in reversed(history_rows) if m.role in ("user", "assistant")]
    system = prompts.SYSTEM.format(currency=settings.CURRENCY)
    user_prompt = prompts.build_user_prompt(body.content, contexts, tool_results)
    policy_specific = bool(re.search(r"\b(my|covered|cover|claim|exclud|deductible|waiting)\b", body.content.lower()))
    m = Message(id=new_id("msg"), conversation_id=c.id, role="assistant", content="", citations=citations, suggested_actions=actions)
    s.add(m)

    async def finalize(answer: str, usage: dict) -> None:
        clean, oflags = guardians.check_output(answer, len(citations), owned, policy_specific and not tool_results)
        if "UNGROUNDED" in oflags and MODE == "azure-foundry" and not contexts:
            clean = ("I couldn't find this in your documents. You can open your policy for full details, or I can connect you with our team.")
        m.content = clean
        m.grounded = "UNGROUNDED" not in oflags
        m.guardrail_flags = flags + oflags
        if not m.grounded or not contexts and not tool_results:
            m.suggested_actions = [*actions, {"type": "HANDOFF", "ref": c.id, "label": "Talk to a person"}]
        used_m = {x["n"] for x in citations if f"[{x['n']}]" in clean}
        m.citations = [x for x in citations if x["n"] in used_m] or citations[:3]
        m.tokens_in = int(usage.get("prompt_tokens") or len(user_prompt) // 4)
        m.tokens_out = int(usage.get("completion_tokens") or len(clean) // 4)
        m.latency_ms = int((time.perf_counter() - started) * 1000)
        await redis.incrby(budget_key, m.tokens_in + m.tokens_out)
        await redis.expire(budget_key, 172800)
        emit(s, "ai.message.answered.v1", {"conversation_id": c.id, "message_id": m.id, "user_id": user.sub, "tokens_in": m.tokens_in,
             "tokens_out": m.tokens_out, "latency_ms": m.latency_ms, "grounded": m.grounded, "mode": MODE, "prompt_version": prompts.PROMPT_VERSION,
             "citations": len(m.citations), "guardrail_flags": m.guardrail_flags}, aggregate_id=c.id, actor_id=user.sub)
        await s.commit()

    if MODE == "local-extractive":
        answer = local_answer(body.content, contexts, tool_results)
        await finalize(answer, {})
        return _respond(request, [m.content], m)

    async def stream() -> AsyncIterator[bytes]:
        buf, usage = [], {}
        try:
            async for piece, u in azure_stream(system, user_prompt, history):
                if piece:
                    buf.append(piece)
                    yield _sse("token", {"text": piece})
                usage = u or usage
            await finalize("".join(buf), usage)
            yield _sse("done", msg_out(m))
        except Exception as exc:  # degrade gracefully to the grounded extractive answer
            log.exception("model call failed")
            await finalize(local_answer(body.content, contexts, tool_results), {})
            yield _sse("error", {"code": "AI_UPSTREAM_ERROR", "detail": str(exc)[:200]})
            yield _sse("done", msg_out(m))

    if "text/event-stream" in request.headers.get("accept", ""):
        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    async for _ in stream():
        pass
    return JSONResponse(json.loads(json.dumps(msg_out(m), default=str)))


def _sse(event: str, data: dict) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n".encode()


def _respond(request: Request, pieces: list[str], m: Message):
    if "text/event-stream" in request.headers.get("accept", ""):
        async def gen() -> AsyncIterator[bytes]:
            for p in pieces:
                for word in re.split(r"(\s+)", p):
                    if word:
                        yield _sse("token", {"text": word})
            yield _sse("done", msg_out(m))

        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    return JSONResponse(json.loads(json.dumps(msg_out(m), default=str)))


# ================================================================== task endpoints: summarisation, premium explanation, claims analysis
async def complete(system: str, prompt: str) -> tuple[str, dict]:
    """Non-streaming completion via Azure AI Foundry; returns ("", {}) when no model is configured."""
    if MODE != "azure-foundry":
        return "", {}
    text, usage = [], {}
    async for piece, u in azure_stream(system, prompt, []):
        text.append(piece)
        usage = u or usage
    return "".join(text), usage


TASK_SYSTEM = prompts.SYSTEM + "\nYou are now producing a structured {task}. Use short headings and bullet points. Cite context blocks as [n]."


def _cites(chunks: list[dict]) -> list[dict]:
    return [{"n": i, "doc_id": x["doc_id"], "version": x["version"], "title": x["title"], "section": x["section_path"], "page": x["page_from"],
             "download_url": f"/v1/documents/{x['doc_id']}/download?version={x['version']}"} for i, x in enumerate(chunks, start=1)]


def _section_lines(chunks: list[dict], key: str, limit: int = 5) -> list[str]:
    out = []
    for i, c in enumerate(chunks, start=1):
        if key in c.get("section_path", "").lower():
            for sent in re.split(r"(?<=[.!?])\s+", c["content"].split("\n", 1)[-1]):
                if len(sent.strip()) > 15 and len(out) < limit:
                    out.append(f"- {sent.strip()} [{i}]")
    return out


async def _audit_task(s: AsyncSession, user: CurrentUser, task: str, ref: str, usage: dict, grounded: bool) -> None:
    emit(s, "ai.task.completed.v1", {"task": task, "reference_id": ref, "user_id": user.sub, "mode": MODE, "grounded": grounded,
         "tokens": int(usage.get("total_tokens") or 0), "prompt_version": prompts.PROMPT_VERSION}, aggregate_id=ref, actor_id=user.sub)
    await s.commit()


@router.post("/v1/assistant/policies/{policy_id}/summary", tags=["Assistant tasks"])
async def summarize_policy(policy_id: str, s: Session, user: CurrentUser = Depends(ASSIST)) -> dict:
    pol = await policy.get(f"/v1/policies/{policy_id}", user.token)
    res = await rag.post("/v1/rag/search", user.token, json={"query": f"{pol['product_name']} cover exclusions waiting period deductible claims documents",
                                                              "top_k": 10, "filters": {"product_codes": [pol["product_code"]], "policy_ids": [pol["id"]]}})
    chunks, _dropped = guardians.scrub_context(res["chunks"])
    llm, usage = await complete(TASK_SYSTEM.format(currency=settings.CURRENCY, task="policy summary"),
                                prompts.build_user_prompt(f"Summarise policy {pol['policy_no']} for the customer: what is covered, key limits, "
                                                          f"main exclusions, waiting periods and how to claim. Policy data: {json.dumps(pol, default=str)[:3000]}",
                                                          chunks, []))
    if not llm:
        lines = [f"**{pol['product_name']}** - policy {pol['policy_no']} ({pol['status']}), {pol['start_date']} to {pol['end_date']}",
                 f"- Sum insured: {pol['sum_insured']['amount']} {pol['sum_insured']['currency']}; premium {pol['annual_premium']['amount']} ({pol['payment_plan'].lower()})",
                 "- Covers: " + ", ".join(c["name"] for c in pol["coverages"]),
                 "- Add-ons: " + (", ".join(pol["riders"]) or "none")]
        for title, key in (("Main exclusions", "exclusion"), ("Deductibles", "deductible"), ("Waiting periods", "waiting"), ("How to claim", "claim")):
            sec = _section_lines(chunks, key, 4)
            if sec:
                lines += [f"\n**{title}**", *sec]
        llm = "\n".join(lines)
    answer, flags = guardians.check_output(llm, len(chunks), {pol["policy_no"]}, policy_specific=False)
    await _audit_task(s, user, "POLICY_SUMMARY", pol["id"], usage, bool(chunks))
    return {"policy_id": pol["id"], "summary": answer, "citations": _cites(chunks), "mode": MODE, "guardrail_flags": flags}


@router.post("/v1/assistant/quotes/{quote_id}/explain", tags=["Assistant tasks"])
async def explain_premium(quote_id: str, s: Session, user: CurrentUser = Depends(ASSIST)) -> dict:
    q = await quotes.get(f"/v1/quotes/{quote_id}", user.token)
    p = q["premium"]
    facts = json.dumps({"product": q["product_name"], "sum_insured": q["sum_insured"], "breakdown": p}, default=str)[:4000]
    llm, usage = await complete(TASK_SYSTEM.format(currency=settings.CURRENCY, task="premium explanation"),
                                f"<<<TOOL_RESULT quote>>>\n{facts}\n<<<END_TOOL_RESULT>>>\nExplain in plain language why the premium is what it is, "
                                "which factors increased or reduced it, and one or two legitimate ways the customer could change it (e.g. deductible, riders).")
    if not llm:
        cur = p["currency"]
        lines = [f"Your {q['product_name']} premium is **{p['total_premium']} {cur}** including taxes.",
                 f"- It starts from a base premium of {p['base_premium']} {cur} for a sum insured of {q['sum_insured']}."]
        lines += [f"- {x['code'].replace('_', ' ').title()} added {x['amount']} {cur}." for x in p["loadings"]]
        lines += [f"- {x['code'].replace('_', ' ').title()} add-on costs {x['amount']} {cur}." for x in p["riders"]]
        lines += [f"- {x['code'].replace('_', ' ').title()} saved you {x['amount']} {cur}." for x in p["discounts"]]
        lines += [f"- {t_['code']} at {t_['rate_pct']}% adds {t_['amount']} {cur}." for t_ in p["taxes"]]
        lines += ["", "Ways to change it: remove optional add-ons you don't need, choose a higher voluntary deductible where offered, "
                  "or pay annually instead of in instalments (instalment plans carry a small loading)."]
        llm = "\n".join(lines)
    await _audit_task(s, user, "PREMIUM_EXPLANATION", q["id"], usage, True)
    return {"quote_id": q["id"], "explanation": redact(llm), "factors": p.get("explanations", []), "mode": MODE}


@router.post("/v1/assistant/claims/{claim_id}/analysis", tags=["Assistant tasks"])
async def analyse_claim(claim_id: str, s: Session, user: CurrentUser = Depends(require_roles("CLAIMS_ADJUSTER", "CLAIMS_MANAGER"))) -> dict:
    """Advisory claims analysis for adjusters (CMP-09: the AI never decides; a human records the decision)."""
    c = await claims.get(f"/v1/claims/{claim_id}", user.token)
    pol = await policy.get(f"/v1/policies/{c['policy_id']}", user.token)
    res = await rag.post("/v1/rag/search", user.token, json={"query": f"{c['claim_type'].replace('_', ' ').lower()} {c['description']} exclusions deductible",
                                                              "top_k": 8, "filters": {"product_codes": [c["product_code"]], "policy_ids": [c["policy_id"]]}})
    chunks, _dropped = guardians.scrub_context(res["chunks"])
    checks = []
    checks.append(("Policy in force on loss date", pol["start_date"] <= c["loss_date"] <= pol["end_date"] and pol["status"] in ("ACTIVE", "GRACE", "EXPIRED")))
    checks.append(("Claim within remaining sum insured", float(c["amount_claimed"]["amount"]) <= float(pol["sum_insured"]["amount"])))
    checks.append(("All required documents received", all(d["received"] for d in c["required_documents"])))
    checks.append(("No fraud indicators", c["fraud_score"] < 20))
    llm, usage = await complete(TASK_SYSTEM.format(currency=settings.CURRENCY, task="claims analysis for an adjuster"),
                                prompts.build_user_prompt(f"Analyse claim {c['claim_no']}: {c['description']}. Claim data: {json.dumps(c, default=str)[:2500]}. "
                                                          "List coverage considerations, relevant exclusions with citations, missing information and next steps. "
                                                          "Do NOT recommend approve/reject; the adjuster decides.", chunks, []))
    if not llm:
        lines = [f"**Claim {c['claim_no']}** - {c['claim_type'].replace('_', ' ').lower()}, claimed {c['amount_claimed']['amount']} {c['amount_claimed']['currency']}, "
                 f"fraud score {c['fraud_score']} ({c['route']})", "", "**Automated checks**"]
        lines += [f"- {'OK' if ok else 'ATTENTION'}: {name}" for name, ok in checks]
        if c["flags"]:
            lines.append("- Flags: " + ", ".join(c["flags"]))
        ex = _section_lines(chunks, "exclusion", 5)
        if ex:
            lines += ["", "**Exclusions to consider**", *ex]
        ded = _section_lines(chunks, "deductible", 2)
        if ded:
            lines += ["", "**Deductibles**", *ded]
        missing = [d["category"] for d in c["required_documents"] if not d["received"]]
        lines += ["", "**Next steps**", f"- Request missing documents: {', '.join(missing)}" if missing else "- Documents complete: proceed to assessment",
                  "- Verify loss circumstances against the exclusions above before recording a decision."]
        llm = "\n".join(lines)
    answer, flags = guardians.check_output(llm, len(chunks), {pol["policy_no"]}, policy_specific=False)
    await _audit_task(s, user, "CLAIM_ANALYSIS", c["id"], usage, bool(chunks))
    return {"claim_id": c["id"], "analysis": answer, "checks": [{"check": n, "passed": ok} for n, ok in checks], "citations": _cites(chunks),
            "advisory_only": True, "mode": MODE, "guardrail_flags": flags}


@router.post("/v1/assistant/messages/{message_id}/feedback", status_code=204)
async def feedback(message_id: str, body: Feedback, s: Session, user: CurrentUser = Depends(ASSIST)):
    m = await s.get(Message, message_id)
    if not m or (await s.get(Conversation, m.conversation_id)).user_id != user.sub:
        raise not_found("message")
    m.rating, m.feedback = body.rating, redact(body.comment or "")
    await s.commit()
    from fastapi import Response

    return Response(status_code=204)


@router.post("/v1/assistant/conversations/{conversation_id}/handoff")
async def handoff(conversation_id: str, s: Session, user: CurrentUser = Depends(ASSIST)) -> dict:
    c = await _conv(s, conversation_id, user)
    c.status = "HANDED_OFF"
    emit(s, "ai.handoff.requested.v1", {"conversation_id": c.id, "user_id": user.sub, "reason": "CUSTOMER_REQUEST"}, aggregate_id=c.id, actor_id=user.sub)
    await s.commit()
    return {"id": c.id, "status": c.status, "message": "A member of our team will contact you shortly."}


@router.get("/v1/admin/assistant/metrics")
async def metrics(s: Session, _: CurrentUser = Depends(require_roles("ADMIN", "AI_OWNER", "ANALYST"))) -> dict:
    total = (await s.execute(select(func.count()).select_from(Message).where(Message.role == "assistant", Message.tokens_out > 0))).scalar() or 0
    grounded = (await s.execute(select(func.count()).select_from(Message).where(Message.role == "assistant", Message.grounded, Message.tokens_out > 0))).scalar() or 0
    guard = (await s.execute(select(func.count()).select_from(Message).where(func.jsonb_array_length(Message.guardrail_flags) > 0))).scalar() or 0
    up = (await s.execute(select(func.count()).select_from(Message).where(Message.rating == "UP"))).scalar() or 0
    rated = (await s.execute(select(func.count()).select_from(Message).where(Message.rating.is_not(None)))).scalar() or 0
    return {"mode": MODE, "prompt_version": prompts.PROMPT_VERSION, "conversations": (await s.execute(select(func.count()).select_from(Conversation))).scalar(),
            "messages": total, "grounded_pct": round(grounded * 100 / total, 1) if total else None, "guardrail_hits": guard,
            "handoffs": (await s.execute(select(func.count()).select_from(Conversation).where(Conversation.status == "HANDED_OFF"))).scalar(),
            "tokens": (await s.execute(select(func.coalesce(func.sum(Message.tokens_in + Message.tokens_out), 0)))).scalar(),
            "thumbs_up_pct": round(up * 100 / rated, 1) if rated else None}


app = create_service_app(settings, title="AI Assistant Service", routers=[router])
