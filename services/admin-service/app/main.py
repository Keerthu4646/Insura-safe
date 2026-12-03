"""admin-service: back-office BFF — dashboard, approvals inbox (maker-checker), staff provisioning, feature flags, settings."""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from insurasafe_common.app import Runtime, create_service_app
from insurasafe_common.db import Base, JSONType, get_database, get_session
from insurasafe_common.errors import ApiError, conflict, forbidden, not_found
from insurasafe_common.events import emit, short_type
from insurasafe_common.ids import Email, new_id
from insurasafe_common.security import CurrentUser, require_roles
from insurasafe_common.settings import ServiceSettings
from insurasafe_common.web import ServiceClient, check_if_match, decode_cursor, etag, idempotent, page
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import DateTime, Integer, String, Text, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column


class Settings(ServiceSettings):
    APP_NAME: str = "admin-service"
    PORT: int = 8011
    DATABASE_URL: str = "postgresql+asyncpg://insurasafe:insurasafe@localhost:5432/admin_db"


settings = Settings()
policy = ServiceClient(settings.POLICY_URL)
premium = ServiceClient(settings.PREMIUM_URL)
claims = ServiceClient(settings.CLAIMS_URL)
analytics = ServiceClient(settings.ANALYTICS_URL)
assistant = ServiceClient(settings.ASSISTANT_URL)
DEFAULT_FLAGS = {"FF_AI_ASSISTANT": True, "FF_AI_TOOL_CALLING": True, "FF_AZURE_AI_SEARCH": False, "FF_DOC_INTELLIGENCE_OCR": False,
                 "FF_SEMANTIC_POLICY_SEARCH": True, "FF_AUTO_UNDERWRITING": True, "FF_FAST_TRACK_CLAIMS": False, "FF_AGENT_PORTAL": False,
                 "FF_ENTRA_STAFF_SSO": False, "FF_INSTALMENTS": True, "FF_KAFKA_BUS": False}
# uw_* values are informational: the authoritative bands live in the published risk ruleset (premium-service)
DEFAULT_SETTINGS = {"currency": settings.CURRENCY, "free_look_days": 30, "grace_days": 30, "quote_validity_days": 30, "uw_approve_below": 40,
                    "uw_decline_from": 70, "claims_adjuster_limit": 200000, "claims_manager_limit": 2000000}


class ApprovalTask(Base):
    __tablename__ = "approval_tasks"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    type: Mapped[str] = mapped_column(String(30), index=True)
    subject_ref: Mapped[str] = mapped_column(String(60), index=True)
    status: Mapped[str] = mapped_column(String(10), default="OPEN", index=True)
    maker_id: Mapped[str] = mapped_column(String(40), default="system")
    required_role: Mapped[str] = mapped_column(String(30))
    summary: Mapped[str] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    decided_by: Mapped[str | None] = mapped_column(String(40), nullable=True)
    decision: Mapped[str | None] = mapped_column(String(10), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class KeyValue(Base):
    __tablename__ = "kv"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSONType)
    version: Mapped[int] = mapped_column(Integer, default=1)


def t_out(t: ApprovalTask) -> dict:
    return {"id": t.id, "type": t.type, "subject_ref": t.subject_ref, "status": t.status, "maker_id": t.maker_id, "required_role": t.required_role,
            "summary": t.summary, "details": t.details, "decided_by": t.decided_by, "decision": t.decision, "comment": t.comment,
            "due_at": t.due_at, "created_at": t.created_at}


router = APIRouter(tags=["Admin"])
Session = Annotated[AsyncSession, Depends(get_session)]
STAFF = require_roles("STAFF")


async def _safe(coro: Any, default: Any = None) -> Any:
    try:
        return await coro
    except ApiError:
        return default


@router.get("/v1/admin/dashboard")
async def dashboard(s: Session, user: CurrentUser = Depends(STAFF)) -> dict:
    tok = user.token
    today = date.today()
    open_tasks = (await s.execute(select(ApprovalTask.type, func.count()).where(ApprovalTask.status == "OPEN").group_by(ApprovalTask.type))).all()
    rq, cq, kp, ai = await asyncio.gather(
        _safe(policy.get("/v1/admin/policies/review-queue?limit=100", tok)) if user.has("UNDERWRITER", "ADMIN") else asyncio.sleep(0),
        _safe(claims.get("/v1/admin/claims/queue?limit=100", tok)) if user.has("CLAIMS_ADJUSTER", "CLAIMS_MANAGER", "ADMIN", "FINANCE") else asyncio.sleep(0),
        _safe(analytics.get(f"/v1/admin/analytics/kpis?from={today.replace(day=1)}&to={today}", tok)) if user.has("ANALYST", "ADMIN", "FINANCE", "SUPER_ADMIN") else asyncio.sleep(0),
        _safe(assistant.get("/v1/admin/assistant/metrics", tok)) if user.has("ADMIN", "AI_OWNER", "ANALYST") else asyncio.sleep(0))
    claims_items = (cq or {}).get("items", [])
    now = datetime.now().astimezone()
    return {"pending_approvals": sum(n for _, n in open_tasks), "approvals_by_type": dict(open_tasks),
            "referred_proposals": len((rq or {}).get("items", [])) if rq else None, "open_claims": len(claims_items) if cq else None,
            "claims_breaching_sla": sum(1 for c in claims_items if datetime.fromisoformat(c["sla_due_at"]) < now) if cq else None,
            "gwp_mtd": (kp or {}).get("gwp"), "policies_in_force": (kp or {}).get("policies_in_force"), "kpis": kp,
            "ai_guardrail_hits": (ai or {}).get("guardrail_hits"), "ai": ai, "roles": user.roles}


@router.get("/v1/admin/approvals")
async def approvals(s: Session, type: str | None = None, status: str = "OPEN", limit: int = Query(50, ge=1, le=100), cursor: str | None = None,
                    user: CurrentUser = Depends(STAFF)) -> dict:
    off = decode_cursor(cursor)
    stmt = select(ApprovalTask).where(ApprovalTask.status == status).order_by(ApprovalTask.due_at)
    if not user.has("ADMIN", "SUPER_ADMIN"):
        stmt = stmt.where(ApprovalTask.required_role.in_(user.roles))
    if type:
        stmt = stmt.where(ApprovalTask.type == type)
    rows = (await s.execute(stmt.offset(off).limit(limit + 1))).scalars().all()
    return page([t_out(t) for t in rows[:limit]], off, limit, len(rows) > limit)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["APPROVE", "REJECT"]
    comment: str = Field(min_length=3, max_length=2000)
    reason_code: str | None = None
    loading_pct: float | None = None


@router.post("/v1/admin/approvals/{task_id}/decide")
async def decide(task_id: str, body: Decision, s: Session, user: CurrentUser = Depends(STAFF)) -> dict:
    t = await s.get(ApprovalTask, task_id, with_for_update=True)
    if not t:
        raise not_found("approval_task")
    if t.status != "OPEN":
        raise conflict("STATE_CONFLICT", f"Task is {t.status}")
    if t.maker_id == user.sub:
        raise conflict("MAKER_CHECKER_REQUIRED", "You cannot approve a change you made")
    if t.required_role not in user.roles:
        raise forbidden("FORBIDDEN_ROLE", f"Requires {t.required_role}")
    if t.type == "PROPOSAL_REFERRAL":
        dec = {"APPROVE": "APPROVE_WITH_LOADING" if body.loading_pct else "APPROVE", "REJECT": "DECLINE"}[body.decision]
        await policy.post(f"/v1/admin/policies/{t.subject_ref}/decision", user.token, json={"decision": dec, "loading_pct": body.loading_pct or 0,
                          "reason_code": body.reason_code or ("UW_APPROVED" if body.decision == "APPROVE" else "UW_DECLINED"), "notes": body.comment})
    elif t.type == "RULESET_PUBLISH":
        if body.decision == "APPROVE":
            await premium.post(f"/v1/admin/rulesets/{t.subject_ref}/publish", user.token, json={"comment": body.comment})
    elif t.type == "RISK_RULES_PUBLISH":
        if body.decision == "APPROVE":
            await premium.post(f"/v1/admin/risk-rulesets/{t.subject_ref}/publish", user.token, json={"comment": body.comment})
    t.status, t.decision, t.decided_by, t.comment = ("APPROVED" if body.decision == "APPROVE" else "REJECTED"), body.decision, user.sub, body.comment
    emit(s, "admin.approval.decided.v1", {"task_id": t.id, "type": t.type, "subject_ref": t.subject_ref, "decision": body.decision}, aggregate_id=t.id, actor_id=user.sub)
    await s.commit()
    return t_out(t)


class StaffProvision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: Email
    first_name: str = ""
    last_name: str = ""
    roles: list[str] = Field(min_length=1)
    justification: str = Field(min_length=5)


@router.post("/v1/admin/staff", status_code=202)
async def provision(body: StaffProvision, request: Request, s: Session, user: CurrentUser = Depends(require_roles("ADMIN", "SUPER_ADMIN"))):
    async def run() -> dict:
        emit(s, "admin.user.provision_requested.v1", body.model_dump(), aggregate_id=body.email, actor_id=user.sub)
        await s.commit()
        return {"message": "Provisioning requested; the user will receive a set-password e-mail.", "task_id": None}

    return await idempotent(request, user.sub, 202, run)


async def _kv(s: AsyncSession, key: str, default: dict) -> KeyValue:
    row = await s.get(KeyValue, key)
    if row is None:
        row = KeyValue(key=key, value=default, version=1)
        s.add(row)
        await s.flush()
    return row


class Flags(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[dict[str, Any]]


@router.get("/v1/admin/feature-flags")
async def get_flags(response: Response, s: Session, _: CurrentUser = Depends(require_roles("ADMIN", "SUPER_ADMIN"))) -> dict:
    row = await _kv(s, "flags", DEFAULT_FLAGS)
    await s.commit()
    response.headers["ETag"] = etag(row.version)
    return {"items": [{"key": k, "enabled": v} for k, v in row.value.items()]}


@router.put("/v1/admin/feature-flags")
async def put_flags(body: Flags, request: Request, response: Response, s: Session, user: CurrentUser = Depends(require_roles("SUPER_ADMIN"))) -> dict:
    row = await _kv(s, "flags", DEFAULT_FLAGS)
    check_if_match(request, row.version)
    new = dict(row.value)
    for it in body.items:
        if it.get("key") not in DEFAULT_FLAGS:
            raise ApiError(422, "FLAG_UNKNOWN", "Unknown feature flag", str(it.get("key")))
        new[it["key"]] = bool(it.get("enabled"))
    row.value, row.version = new, row.version + 1
    emit(s, "admin.setting.changed.v1", {"key": "feature-flags", "scope": "global", "value": new}, aggregate_id="flags", actor_id=user.sub)
    await s.commit()
    response.headers["ETag"] = etag(row.version)
    return {"items": [{"key": k, "enabled": v} for k, v in new.items()]}


@router.get("/v1/admin/settings")
async def get_settings(response: Response, s: Session, _: CurrentUser = Depends(require_roles("ADMIN", "SUPER_ADMIN"))) -> dict:
    row = await _kv(s, "settings", DEFAULT_SETTINGS)
    await s.commit()
    response.headers["ETag"] = etag(row.version)
    return {"items": [{"key": k, "value": v, "scope": "global"} for k, v in row.value.items()]}


@router.put("/v1/admin/settings")
async def put_settings(body: Flags, request: Request, response: Response, s: Session, user: CurrentUser = Depends(require_roles("SUPER_ADMIN"))) -> dict:
    row = await _kv(s, "settings", DEFAULT_SETTINGS)
    check_if_match(request, row.version)
    new = {**row.value, **{it["key"]: it["value"] for it in body.items if "key" in it}}
    row.value, row.version = new, row.version + 1
    emit(s, "admin.setting.changed.v1", {"key": "settings", "scope": "global", "value": new}, aggregate_id="settings", actor_id=user.sub)
    await s.commit()
    response.headers["ETag"] = etag(row.version)
    return {"items": [{"key": k, "value": v, "scope": "global"} for k, v in new.items()]}


# ------------------------------------------------------------------ events -> approvals inbox
async def _open(s: AsyncSession, typ: str, ref: str, role: str, summary: str, details: dict, maker: str = "system", hours: int = 48) -> None:
    if (await s.execute(select(ApprovalTask.id).where(ApprovalTask.type == typ, ApprovalTask.subject_ref == ref, ApprovalTask.status == "OPEN"))).first():
        return
    s.add(ApprovalTask(id=new_id("apt"), type=typ, subject_ref=ref, required_role=role, summary=summary, details=details, maker_id=maker,
                       due_at=datetime.now().astimezone() + timedelta(hours=hours)))


async def _close(s: AsyncSession, typ: str, ref: str, status: str) -> None:
    for t in (await s.execute(select(ApprovalTask).where(ApprovalTask.type == typ, ApprovalTask.subject_ref == ref, ApprovalTask.status == "OPEN"))).scalars():
        t.status = status


async def on_event(s: AsyncSession, e: dict) -> None:
    t, dt = short_type(e), e["data"]
    if t == "policy.proposal.referred.v1":
        await _open(s, "PROPOSAL_REFERRAL", dt["proposal_id"], "UNDERWRITER", f"Proposal {dt['proposal_id']} ({dt.get('product_code', '')}) risk score {dt.get('risk_score')}",
                    {"reasons": dt.get("reasons", []), "customer_id": dt.get("customer_id")}, maker=dt.get("customer_id", "system"))
    elif t in ("policy.proposal.approved.v1", "policy.proposal.declined.v1"):
        await _close(s, "PROPOSAL_REFERRAL", dt["proposal_id"], "APPROVED" if "approved" in t else "REJECTED")
    elif t == "premium.ruleset.drafted.v1":
        await _open(s, "RULESET_PUBLISH", dt["ruleset_id"], "ACTUARY", f"Premium ruleset for {dt['product_code']} awaiting actuarial approval",
                    {"product_code": dt["product_code"]}, maker=dt.get("maker_id", e.get("actorid", "system")), hours=72)
    elif t == "premium.ruleset.published.v1":
        await _close(s, "RULESET_PUBLISH", dt["ruleset_id"], "APPROVED")
    elif t == "premium.risk_ruleset.drafted.v1":
        await _open(s, "RISK_RULES_PUBLISH", dt["ruleset_id"], "ACTUARY", f"Underwriting risk rules '{dt.get('name', '')}' awaiting approval",
                    {}, maker=dt.get("maker_id", e.get("actorid", "system")), hours=72)
    elif t == "premium.risk_ruleset.published.v1":
        await _close(s, "RISK_RULES_PUBLISH", dt["ruleset_id"], "APPROVED")
    elif t == "claims.claim.triaged.v1" and dt.get("route") == "SIU":
        await _open(s, "CLAIM_SIU_REVIEW", dt["claim_id"], "CLAIMS_MANAGER", f"Claim {dt.get('claim_no')} routed to SIU (fraud score {dt['fraud_score']})",
                    {"flags": dt.get("flags", [])}, maker=dt.get("customer_id", "system"))
    elif t in ("claims.claim.approved.v1", "claims.claim.rejected.v1"):
        await _close(s, "CLAIM_SIU_REVIEW", dt["claim_id"], "APPROVED" if "approved" in t else "REJECTED")
    elif t == "ai.handoff.requested.v1":
        await _open(s, "CUSTOMER_HANDOFF", dt["conversation_id"], "SUPPORT", "Customer asked to talk to a person (AI assistant hand-off)",
                    {"user_id": dt.get("user_id")}, maker=dt.get("user_id", "system"), hours=4)


async def seed(rt: Runtime) -> None:
    async with get_database().sessionmaker() as s:
        await _kv(s, "flags", DEFAULT_FLAGS)
        await _kv(s, "settings", DEFAULT_SETTINGS)
        await s.commit()


app = create_service_app(settings, title="Admin Service", routers=[router], startup=[seed], handlers={
    "policy.proposal.*": on_event, "premium.ruleset.*": on_event, "premium.risk_ruleset.*": on_event, "claims.claim.*": on_event, "ai.handoff.requested.v1": on_event})
_ = Integer
