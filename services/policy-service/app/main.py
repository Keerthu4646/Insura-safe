"""policy-service: catalog, proposals & underwriting, issuance, endorsements, renewals, cancellation, search."""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from insurasafe_common.app import Runtime, create_service_app
from insurasafe_common.catalog import PRODUCTS
from insurasafe_common.db import get_database, get_session
from insurasafe_common.errors import ApiError, conflict, forbidden, not_found, unprocessable
from insurasafe_common.events import emit
from insurasafe_common.ids import d, money, new_id, q2
from insurasafe_common.security import CurrentUser, require_roles
from insurasafe_common.settings import ServiceSettings
from insurasafe_common.web import ServiceClient, decode_cursor, idempotent, page
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .domain import LINE3, POLICY_TRANSITIONS, PROPOSAL_TRANSITIONS, IllegalTransition, decision_for, risk_score, transition
from .models import CustomerRef, Endorsement, Policy, PolicyNumberSeq, Product, Proposal, StatusHistory

log = logging.getLogger("policy-service")
STOPWORDS = {"the", "and", "for", "with", "my", "our", "your", "cover", "covers", "insurance", "policy", "plan", "what", "which", "does", "need"}


class Settings(ServiceSettings):
    APP_NAME: str = "policy-service"
    PORT: int = 8003
    DATABASE_URL: str = "postgresql+asyncpg://insurasafe:insurasafe@localhost:5432/policy_db"
    REQUIRE_KYC: bool = True
    FREE_LOOK_DAYS: int = 30  # online sale (CMP-03, proposed)
    GRACE_DAYS: int = 30
    RENEWAL_NOTICE_DAYS: int = 30


settings = Settings()
quotes = ServiceClient(settings.QUOTE_URL)
premium = ServiceClient(settings.PREMIUM_URL, timeout=3)
rag = ServiceClient(settings.RAG_URL, timeout=8)
router = APIRouter(tags=["Policies"])
Session = Annotated[AsyncSession, Depends(get_session)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Declarations(Strict):
    truthful: Literal[True]
    health_disclosed: bool = False
    prior_claims_disclosed: bool = False


class ProposalRequest(Strict):
    quote_id: str
    quote_version: int
    declarations: Declarations
    payment_plan: Literal["ANNUAL", "HALF_YEARLY", "QUARTERLY", "MONTHLY"] = "ANNUAL"
    start_date: date
    nominee_ids: list[str] = []


class EndorsementRequest(Strict):
    type: Literal["ADDRESS_CHANGE", "ADD_MEMBER", "REMOVE_MEMBER", "SUM_INSURED_CHANGE", "VEHICLE_DETAILS", "NOMINEE_CHANGE", "ADD_RIDER"]
    changes: dict[str, Any]
    effective_date: date


class CancelRequest(Strict):
    reason: Literal["FREE_LOOK", "CUSTOMER_REQUEST", "SOLD_ASSET", "DUPLICATE", "OTHER"]
    effective_date: date | None = None
    comment: str | None = None


class Decision(Strict):
    decision: Literal["APPROVE", "APPROVE_WITH_LOADING", "DECLINE", "REQUEST_INFO"]
    loading_pct: float = Field(default=0, ge=0, le=150)
    exclusions: list[str] = []
    reason_code: str = Field(min_length=2, max_length=60)
    notes: str | None = Field(default=None, max_length=2000)


def product_out(p: Product) -> dict:
    return {"code": p.code, "line": p.line, "name": p.name, "summary": p.summary, "version": p.product_version,
            "coverages": p.coverages, "riders": p.riders, "risk_schema": p.risk_schema,
            "sum_insured_range": {"min": f"{p.si_min:.2f}", "max": f"{p.si_max:.2f}", "label": p.si_label},
            "claim_types": p.claim_types, "required_claim_documents": p.claim_docs, "exclusions": p.exclusions,
            "waiting_periods": p.waiting, "status": p.status}


def proposal_out(p: Proposal) -> dict:
    return {"id": p.id, "quote_id": p.quote_id, "customer_id": p.customer_id, "product_code": p.product_code, "status": p.status,
            "risk_score": p.risk_score, "risk_reasons": p.risk_reasons, "premium": money(p.total_premium, p.currency),
            "sum_insured": money(p.sum_insured, p.currency), "payment_plan": p.payment_plan, "start_date": p.start_date,
            "decision": p.decision, "decision_reason": p.decision_reason, "exclusions": p.exclusions,
            "policy_id": p.policy_id, "created_at": p.created_at}


def policy_out(p: Policy) -> dict:
    return {"id": p.id, "policy_no": p.policy_no, "customer_id": p.customer_id, "product_code": p.product_code,
            "product_name": p.product_name, "line": p.line, "status": p.status, "start_date": p.start_date, "end_date": p.end_date,
            "sum_insured": money(p.sum_insured, p.currency), "annual_premium": money(p.total_premium, p.currency),
            "net_premium": money(p.net_premium, p.currency), "payment_plan": p.payment_plan, "coverages": p.coverages,
            "riders": p.riders, "insured_items": [p.insured_details], "exclusions": p.exclusions,
            "renewal_due_date": p.end_date - timedelta(days=settings.RENEWAL_NOTICE_DAYS), "issued_at": p.issued_at}


def history(s: AsyncSession, entity: str, frm: str | None, to: str, actor: str, reason: str | None = None) -> None:
    s.add(StatusHistory(entity_id=entity, from_status=frm, to_status=to, reason=reason, actor_id=actor))


def move(table: dict, obj: Any, new: str) -> str:
    try:
        transition(table, obj.status, new)
    except IllegalTransition as e:
        raise conflict("STATE_CONFLICT", str(e)) from e
    old, obj.status = obj.status, new
    return old


# ------------------------------------------------------------------ catalog
@router.get("/v1/products")
async def list_products(s: Session, line: str | None = None) -> list[dict]:
    stmt = select(Product).where(Product.status == "ACTIVE").order_by(Product.line, Product.code)
    if line:
        stmt = stmt.where(Product.line == line)
    return [product_out(p) for p in (await s.execute(stmt)).scalars()]


@router.get("/v1/products/{code}")
async def get_product(code: str, s: Session) -> dict:
    p = await s.get(Product, code)
    if not p:
        raise not_found("product")
    return product_out(p)


# ------------------------------------------------------------------ proposals
def _approve(s: AsyncSession, p: Proposal, actor: str) -> None:
    old = move(PROPOSAL_TRANSITIONS, p, "AWAITING_PAYMENT")
    history(s, p.id, old, p.status, actor)
    emit(s, "policy.proposal.approved.v1", {"proposal_id": p.id, "customer_id": p.customer_id, "product_code": p.product_code,
         "premium_total": f"{p.total_premium:.2f}", "currency": p.currency, "plan": p.payment_plan}, aggregate_id=p.id, actor_id=actor)


@router.post("/v1/policies", status_code=201)
async def create_proposal(body: ProposalRequest, request: Request, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER"))):
    async def run() -> dict:
        q = await quotes.get(f"/v1/quotes/{body.quote_id}", user.token)
        if q["status"] != "ACCEPTED":
            raise conflict("QUOTE_NOT_ACCEPTED", "Accept the quote before submitting a proposal")
        if q["version"] != body.quote_version:
            raise conflict("QUOTE_VERSION_MISMATCH", "Quote has a newer version")
        if (q.get("payment_plan") or "ANNUAL") != body.payment_plan:
            raise unprocessable("PLAN_MISMATCH", "Payment plan differs from quote; recalculate the quote with this plan")
        if body.start_date < date.today() or body.start_date > date.today() + timedelta(days=60):
            raise unprocessable("START_DATE_INVALID", "Start date must be within the next 60 days")
        if (await s.execute(select(Proposal).where(Proposal.quote_id == body.quote_id))).scalar_one_or_none():
            raise conflict("DUPLICATE_RESOURCE", "A proposal already exists for this quote")
        prod = await s.get(Product, q["product_code"])
        if not prod or prod.status != "ACTIVE":
            raise unprocessable("PRODUCT_NOT_AVAILABLE", "Product is not available")
        cref = await s.get(CustomerRef, user.sub)
        if settings.REQUIRE_KYC and (cref is None or cref.kyc_status != "VERIFIED"):
            raise unprocessable("KYC_REQUIRED", "Complete KYC in your profile before buying a policy (RR-07)")
        rd = q.get("risk_details", {})
        reg = rd.get("registration_no")
        dup = False
        if reg:
            act = (await s.execute(select(Policy).where(Policy.customer_id == user.sub, Policy.product_code == prod.code,
                                                        Policy.status == "ACTIVE"))).scalars().all()
            dup = any(p.insured_details.get("registration_no") == reg for p in act)
        try:  # configurable risk rules live in premium-service (Risk Scoring); local rules are the fallback
            rs = await premium.post("/v1/risk/score", user.token, json={"product_code": prod.code, "line": prod.line, "sum_insured": q["sum_insured"],
                                    "risk_details": rd, "declarations": body.declarations.model_dump(), "duplicate_active": dup})
            score, reasons = rs["score"], rs["reasons"]
            hard = rs.get("hard_outcome")
            outcome_remote = {"APPROVE": "APPROVED", "REFER": "REFERRED", "DECLINE": "DECLINED"}[rs["decision"]]
            reasons = reasons + [f"risk rules {rs['risk_ruleset_version']} ({rs['category']})"]
        except ApiError as e:
            log.warning("risk service unavailable (%s); using local rules", e.code)
            score, reasons, hard = risk_score(prod.line, prod.code, d(q["sum_insured"]), rd, duplicate_active=dup,
                                              declarations=body.declarations.model_dump())
            outcome_remote = None
        prem = q["premium"]
        p = Proposal(id=new_id("pro"), quote_id=q["id"], quote_version=q["version"], customer_id=user.sub, product_code=prod.code,
                     status="SUBMITTED", risk_score=score, risk_reasons=reasons, sum_insured=d(q["sum_insured"]),
                     net_premium=d(prem["net_premium"]), total_premium=d(prem["total_premium"]), currency=prem["currency"],
                     premium_breakdown=prem, risk_details=rd, riders=q.get("riders", []), term_years=q.get("term_years", 1),
                     payment_plan=body.payment_plan, start_date=body.start_date, declarations=body.declarations.model_dump())
        s.add(p)
        history(s, p.id, None, "SUBMITTED", user.sub)
        emit(s, "policy.proposal.submitted.v1", {"proposal_id": p.id, "risk_score": score, "product_code": prod.code}, aggregate_id=p.id, actor_id=user.sub)
        outcome = outcome_remote or decision_for(score, hard)
        if outcome == "APPROVED":
            p.decision, p.decided_by = "AUTO_APPROVE", "system"
            _approve(s, p, user.sub)
        elif outcome == "REFERRED":
            move(PROPOSAL_TRANSITIONS, p, "REFERRED")
            history(s, p.id, "SUBMITTED", "REFERRED", "system", "; ".join(reasons))
            emit(s, "policy.proposal.referred.v1", {"proposal_id": p.id, "customer_id": p.customer_id, "product_code": p.product_code,
                 "risk_score": score, "reasons": reasons}, aggregate_id=p.id, actor_id=user.sub)
        else:
            move(PROPOSAL_TRANSITIONS, p, "DECLINED")
            p.decision, p.decision_reason = "AUTO_DECLINE", "RISK_SCORE"
            history(s, p.id, "SUBMITTED", "DECLINED", "system", "; ".join(reasons))
            emit(s, "policy.proposal.declined.v1", {"proposal_id": p.id, "customer_id": p.customer_id, "reason_code": "RISK_SCORE"},
                 aggregate_id=p.id, actor_id=user.sub)
        await s.commit()
        return proposal_out(p)

    return await idempotent(request, user.sub, 201, run)


@router.get("/v1/proposals")
async def my_proposals(s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER"))) -> dict:
    rows = (await s.execute(select(Proposal).where(Proposal.customer_id == user.sub).order_by(Proposal.created_at.desc()).limit(100))).scalars()
    return {"items": [proposal_out(p) for p in rows], "next_cursor": None}


@router.get("/v1/proposals/{proposal_id}")
async def get_proposal(proposal_id: str, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER", "UNDERWRITER", "ADMIN", "SUPPORT"))) -> dict:
    p = await s.get(Proposal, proposal_id)
    if not p or (not user.is_staff and p.customer_id != user.sub):
        raise not_found("proposal")
    return proposal_out(p)


# ------------------------------------------------------------------ policies
async def _my_policy(s: AsyncSession, policy_id: str, user: CurrentUser) -> Policy:
    p = await s.get(Policy, policy_id)
    if p is None:
        p = (await s.execute(select(Policy).where(Policy.policy_no == policy_id))).scalar_one_or_none()
    if not p or (not user.is_staff and p.customer_id != user.sub):
        raise not_found("policy")
    return p


@router.get("/v1/policies")
async def list_policies(s: Session, status: str | None = None, line: str | None = None, limit: int = Query(20, ge=1, le=100),
                        cursor: str | None = None, user: CurrentUser = Depends(require_roles("CUSTOMER"))) -> dict:
    off = decode_cursor(cursor)
    stmt = select(Policy).where(Policy.customer_id == user.sub).order_by(Policy.issued_at.desc())
    if status:
        stmt = stmt.where(Policy.status == status)
    if line:
        stmt = stmt.where(Policy.line == line)
    rows = (await s.execute(stmt.offset(off).limit(limit + 1))).scalars().all()
    return page([policy_out(p) for p in rows[:limit]], off, limit, len(rows) > limit)


@router.get("/v1/policies/search")
async def search(s: Session, q: str = Query(min_length=2, max_length=300), mode: Literal["keyword", "semantic", "hybrid"] = "hybrid",
                 user: CurrentUser = Depends(require_roles("CUSTOMER", "STAFF"))) -> dict:
    items: list[dict] = []
    like = f"%{q}%"
    if mode in ("keyword", "hybrid"):
        pol = (await s.execute(select(Policy).where(Policy.customer_id == user.sub, or_(Policy.policy_no.ilike(like), Policy.product_name.ilike(like),
                                                                                        Policy.product_code.ilike(like))).limit(10))).scalars()
        items += [{"kind": "MY_POLICY", "id": p.id, "title": f"{p.policy_no} - {p.product_name}", "snippet": f"Status {p.status}, valid to {p.end_date}",
                   "score": 1.0, "citations": []} for p in pol]
        terms = [w for w in re.findall(r"[a-z0-9]+", q.lower()) if len(w) > 2 and w not in STOPWORDS]
        scored = []
        for p in (await s.execute(select(Product).where(Product.status == "ACTIVE"))).scalars():
            hay = f"{p.code} {p.name} {p.line} {p.summary} {' '.join(c['name'] for c in p.coverages)}".lower()
            hits = sum(1 for t in terms if t in hay or t.rstrip("s") in hay)
            if hits:
                scored.append((hits / max(len(terms), 1), p))
        items += [{"kind": "PRODUCT", "id": p.code, "title": p.name, "snippet": p.summary, "score": round(sc, 3), "citations": []}
                  for sc, p in sorted(scored, key=lambda x: -x[0])[:8]]
    if mode in ("semantic", "hybrid"):
        items.sort(key=lambda i: -i["score"])
        try:
            res = await rag.post("/v1/rag/search", user.token, json={"query": q, "top_k": 8})
            seen = {i["id"] for i in items}
            for ch in res.get("chunks", []):
                meta = ch.get("metadata") or {}
                kind, ident = ("PRODUCT", meta.get("product_code")) if meta.get("visibility") == "PUBLIC_PRODUCT" else ("MY_POLICY", meta.get("policy_id"))
                if not ident or ident in seen:
                    continue
                seen.add(ident)
                items.append({"kind": kind, "id": ident, "title": ch.get("title", ident), "snippet": ch["content"][:240],
                              "score": round(float(ch.get("score", 0)), 4), "citations": [{"doc_id": ch["doc_id"], "version": ch["version"], "section": ch.get("section_path")}]})
        except ApiError as e:
            log.warning("semantic search unavailable: %s", e.detail)
    return {"items": items, "mode": mode}


@router.get("/v1/policies/{policy_id}")
async def get_policy(policy_id: str, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER", "UNDERWRITER", "CLAIMS_ADJUSTER", "CLAIMS_MANAGER", "SUPPORT", "ADMIN", "FINANCE"))) -> dict:
    return policy_out(await _my_policy(s, policy_id, user))


@router.get("/v1/policies/{policy_id}/history")
async def policy_history(policy_id: str, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER", "STAFF"))) -> list[dict]:
    p = await _my_policy(s, policy_id, user)
    rows = (await s.execute(select(StatusHistory).where(StatusHistory.entity_id.in_([p.id, p.proposal_id])).order_by(StatusHistory.at))).scalars()
    return [{"at": r.at, "from_status": r.from_status, "to_status": r.to_status, "reason": r.reason} for r in rows]


@router.post("/v1/policies/{policy_id}/endorsements", status_code=202)
async def endorse(policy_id: str, body: EndorsementRequest, request: Request, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER"))):
    async def run() -> dict:
        p = await _my_policy(s, policy_id, user)
        if p.status not in ("ACTIVE", "GRACE"):
            raise conflict("POLICY_NOT_IN_FORCE", "Policy is not in force")
        if not p.start_date <= body.effective_date <= p.end_date:
            raise unprocessable("EFFECTIVE_DATE_INVALID", "Effective date must be within the policy period")
        delta = Decimal(0)
        if body.type in ("SUM_INSURED_CHANGE", "ADD_RIDER", "ADD_MEMBER", "REMOVE_MEMBER", "VEHICLE_DETAILS"):
            prem = ServiceClient(settings.PREMIUM_URL)
            new_si = body.changes.get("sum_insured", f"{p.sum_insured}")
            riders = sorted(set(p.riders) | ({body.changes["rider"]} if body.type == "ADD_RIDER" and body.changes.get("rider") else set()))
            rd = {**p.insured_details, **(body.changes.get("risk_details") or {})}
            calc = await prem.post("/v1/premium/calculate", user.token, json={"product_code": p.product_code, "sum_insured": str(new_si),
                                   "riders": riders, "risk_details": rd, "payment_plan": p.payment_plan, "channel": "WEB"})
            remaining = max((p.end_date - body.effective_date).days, 0) / max((p.end_date - p.start_date).days, 1)
            delta = q2((d(calc["total_premium"]) - p.total_premium) * Decimal(str(remaining)))
            p.sum_insured, p.riders, p.insured_details = d(new_si), riders, rd
            p.total_premium, p.net_premium = d(calc["total_premium"]), d(calc["net_premium"])
        elif body.type == "ADDRESS_CHANGE":
            p.insured_details = {**p.insured_details, "address": body.changes}
        seq = len((await s.execute(select(Endorsement.id).where(Endorsement.policy_id == p.id))).all()) + 1
        e = Endorsement(id=new_id("end"), policy_id=p.id, seq=seq, type=body.type, changes=body.changes, premium_delta=delta,
                        effective_date=body.effective_date, status="APPLIED")
        s.add(e)
        p.version += 1
        emit(s, "policy.policy.endorsed.v1", {**_policy_event(p, await s.get(CustomerRef, p.customer_id)), "endorsement_id": e.id, "endorsement_seq": seq,
             "endorsement_type": body.type, "premium_delta": f"{delta:.2f}"}, aggregate_id=p.id, actor_id=user.sub)
        await s.commit()
        return {"id": e.id, "seq": seq, "type": e.type, "status": e.status, "premium_delta": money(delta, p.currency)}

    return await idempotent(request, user.sub, 202, run)


@router.post("/v1/policies/{policy_id}/cancel", status_code=202)
async def cancel(policy_id: str, body: CancelRequest, request: Request, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER", "ADMIN"))):
    async def run() -> dict:
        p = await _my_policy(s, policy_id, user)
        eff = body.effective_date or date.today()
        days_in_force = max((eff - p.start_date).days, 0)
        term_days = max((p.end_date - p.start_date).days, 1)
        if body.reason == "FREE_LOOK":
            if (date.today() - p.issued_at.date()).days > settings.FREE_LOOK_DAYS:
                raise unprocessable("FREE_LOOK_EXPIRED", f"Free-look period of {settings.FREE_LOOK_DAYS} days has passed")
            refund = p.total_premium - p.net_premium * Decimal(days_in_force) / Decimal(term_days)  # CMP-03
        else:
            refund = p.total_premium * Decimal(max(term_days - days_in_force, 0)) / Decimal(term_days) * Decimal("0.9")
        old = move(POLICY_TRANSITIONS, p, "CANCELLED")
        history(s, p.id, old, "CANCELLED", user.sub, body.reason)
        refund = q2(max(refund, Decimal(0)))
        emit(s, "policy.policy.cancelled.v1", {"policy_id": p.id, "policy_no": p.policy_no, "customer_id": p.customer_id, "reason": body.reason,
             "effective_date": eff.isoformat(), "refund_basis": "FREE_LOOK" if body.reason == "FREE_LOOK" else "PRO_RATA_90",
             "refund_amount": f"{refund:.2f}", "currency": p.currency}, aggregate_id=p.id, actor_id=user.sub)
        await s.commit()
        return {"policy_id": p.id, "status": p.status, "refund_estimate": money(refund, p.currency)}

    return await idempotent(request, user.sub, 202, run)


@router.post("/v1/policies/{policy_id}/renew", status_code=201)
async def renew(policy_id: str, request: Request, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER"))):
    async def run() -> dict:
        p = await _my_policy(s, policy_id, user)
        if p.status not in ("ACTIVE", "GRACE", "EXPIRED"):
            raise conflict("STATE_CONFLICT", "Policy cannot be renewed")
        if (p.end_date - date.today()).days > 60:
            raise unprocessable("RENEWAL_TOO_EARLY", "Renewal opens 60 days before expiry")
        rd = dict(p.insured_details)
        if "previous_ncb_pct" in rd:  # NCB ladder for claim-free renewal (PR-03)
            ladder = ["0", "20", "25", "35", "45", "50"]
            idx = ladder.index(str(rd["previous_ncb_pct"])) if str(rd["previous_ncb_pct"]) in ladder else 0
            rd["previous_ncb_pct"] = ladder[min(idx + 1, len(ladder) - 1)]
        q = await quotes.post("/v1/quotes", user.token, json={"product_code": p.product_code, "sum_insured": f"{p.sum_insured:.2f}",
                              "riders": p.riders, "risk_details": rd, "payment_plan": p.payment_plan, "channel": "WEB", "renewal_of": p.id})
        return {"renewal_quote_id": q["id"], "premium": {"amount": q["premium"]["total_premium"], "currency": q["premium"]["currency"]},
                "changes": ["No-claim bonus stepped up"] if "previous_ncb_pct" in rd else []}

    return await idempotent(request, user.sub, 201, run)


# ------------------------------------------------------------------ admin
@router.get("/v1/admin/policies")
async def admin_policies(s: Session, status: str | None = None, q: str | None = None, limit: int = Query(20, ge=1, le=100), cursor: str | None = None,
                         _: CurrentUser = Depends(require_roles("STAFF"))) -> dict:
    off = decode_cursor(cursor)
    stmt = select(Policy).order_by(Policy.issued_at.desc())
    if status:
        stmt = stmt.where(Policy.status == status)
    if q:
        stmt = stmt.where(or_(Policy.policy_no.ilike(f"%{q}%"), Policy.product_code.ilike(f"%{q}%")))
    rows = (await s.execute(stmt.offset(off).limit(limit + 1))).scalars().all()
    return page([policy_out(p) for p in rows[:limit]], off, limit, len(rows) > limit)


@router.get("/v1/admin/policies/review-queue")
async def review_queue(s: Session, limit: int = Query(20, ge=1, le=100), cursor: str | None = None,
                       _: CurrentUser = Depends(require_roles("UNDERWRITER", "ADMIN"))) -> dict:
    off = decode_cursor(cursor)
    rows = (await s.execute(select(Proposal).where(Proposal.status == "REFERRED").order_by(Proposal.created_at).offset(off).limit(limit + 1))).scalars().all()
    items = [{"proposal_id": p.id, "customer_id": p.customer_id, "product_code": p.product_code, "risk_score": p.risk_score,
              "risk_reasons": p.risk_reasons, "sum_insured": money(p.sum_insured, p.currency), "premium": money(p.total_premium, p.currency),
              "risk_details": p.risk_details, "submitted_at": p.created_at, "sla_due_at": p.created_at + timedelta(days=2)} for p in rows[:limit]]
    return page(items, off, limit, len(rows) > limit)


@router.post("/v1/admin/policies/{proposal_id}/decision")
async def decide(proposal_id: str, body: Decision, s: Session, user: CurrentUser = Depends(require_roles("UNDERWRITER"))) -> dict:
    p = await s.get(Proposal, proposal_id, with_for_update=True)
    if not p:
        raise not_found("proposal")
    if p.customer_id == user.sub:
        raise forbidden("FORBIDDEN_CONFLICT_OF_INTEREST", "You cannot decide your own proposal")
    if p.status != "REFERRED":
        raise conflict("STATE_CONFLICT", f"Proposal is {p.status}, not REFERRED")
    p.decided_by, p.decision, p.decision_reason, p.decision_notes = user.sub, body.decision, body.reason_code, body.notes
    if body.decision in ("APPROVE", "APPROVE_WITH_LOADING"):
        if body.decision == "APPROVE_WITH_LOADING" and body.loading_pct:
            factor = Decimal(1) + Decimal(str(body.loading_pct)) / 100
            p.net_premium, p.total_premium = q2(p.net_premium * factor), q2(p.total_premium * factor)
        p.exclusions = body.exclusions
        _approve(s, p, user.sub)
    elif body.decision == "DECLINE":
        old = move(PROPOSAL_TRANSITIONS, p, "DECLINED")
        history(s, p.id, old, "DECLINED", user.sub, body.reason_code)
        emit(s, "policy.proposal.declined.v1", {"proposal_id": p.id, "customer_id": p.customer_id, "reason_code": body.reason_code}, aggregate_id=p.id, actor_id=user.sub)
    else:
        history(s, p.id, "REFERRED", "REFERRED", user.sub, f"INFO_REQUESTED: {body.notes or ''}")
        emit(s, "policy.proposal.referred.v1", {"proposal_id": p.id, "customer_id": p.customer_id, "product_code": p.product_code,
             "risk_score": p.risk_score, "reasons": ["Underwriter requested more information: " + (body.notes or "")]}, aggregate_id=p.id, actor_id=user.sub)
    await s.commit()
    return proposal_out(p)


# ------------------------------------------------------------------ events
def _policy_event(p: Policy, c: CustomerRef | None) -> dict:
    return {"policy_id": p.id, "policy_no": p.policy_no, "proposal_id": p.proposal_id, "customer_id": p.customer_id, "customer_name": c.name if c else "",
            "customer_email": c.email if c else "", "product_code": p.product_code, "product_name": p.product_name, "line": p.line,
            "start_date": p.start_date.isoformat(), "end_date": p.end_date.isoformat(), "sum_insured": f"{p.sum_insured:.2f}",
            "total_premium": f"{p.total_premium:.2f}", "net_premium": f"{p.net_premium:.2f}", "currency": p.currency,
            "payment_plan": p.payment_plan, "coverages": p.coverages, "riders": p.riders, "insured_details": p.insured_details,
            "exclusions": p.exclusions, "status": p.status}


def _add_years(dt: date, years: int) -> date:
    try:
        return dt.replace(year=dt.year + years)
    except ValueError:  # 29 Feb
        return dt.replace(year=dt.year + years, day=28)


async def _next_policy_no(s: AsyncSession, line: str) -> str:
    l3, yr = LINE3.get(line, "GEN"), date.today().year
    seq = await s.get(PolicyNumberSeq, (l3, yr), with_for_update=True)
    if seq is None:
        seq = PolicyNumberSeq(line3=l3, year=yr, last=0)
        s.add(seq)
    seq.last += 1
    return f"POL-{l3}-{yr}-{seq.last:06d}"


async def on_payment_succeeded(s: AsyncSession, e: dict) -> None:
    data = e["data"]
    if data.get("purpose") not in ("NEW_POLICY", "RENEWAL"):
        if data.get("purpose") == "INSTALMENT" and data.get("policy_id"):
            pol = await s.get(Policy, data["policy_id"])
            if pol and pol.status in ("GRACE", "LAPSED"):
                old = pol.status
                pol.status = "ACTIVE"
                history(s, pol.id, old, "ACTIVE", "system", "Instalment paid")
        return
    p = await s.get(Proposal, data["reference_id"], with_for_update=True)
    if not p or p.status != "AWAITING_PAYMENT":
        return
    prod = await s.get(Product, p.product_code)
    if not prod or prod.status != "ACTIVE":  # compensation (saga 5.1)
        move(PROPOSAL_TRANSITIONS, p, "DECLINED")
        p.decision_reason = "ISSUANCE_FAILED"
        emit(s, "policy.proposal.declined.v1", {"proposal_id": p.id, "customer_id": p.customer_id, "reason_code": "ISSUANCE_FAILED",
             "payment_id": data["payment_id"], "refund_required": True}, aggregate_id=p.id)
        return
    end = _add_years(p.start_date, p.term_years) - timedelta(days=1)
    if prod.line == "TRAVEL":
        days = int(p.risk_details.get("trip_days") or 0) or int(p.risk_details.get("duration_months", 12)) * 30
        end = p.start_date + timedelta(days=days - 1)
    pol = Policy(id=new_id("pol"), policy_no=await _next_policy_no(s, prod.line), proposal_id=p.id, customer_id=p.customer_id,
                 product_code=prod.code, product_name=prod.name, line=prod.line, status="ACTIVE", start_date=p.start_date, end_date=end,
                 sum_insured=p.sum_insured, net_premium=p.net_premium, total_premium=p.total_premium, currency=p.currency,
                 payment_plan=p.payment_plan, coverages=prod.coverages, riders=p.riders, insured_details=p.risk_details,
                 exclusions=p.exclusions, renewed_from_id=None)
    s.add(pol)
    p.policy_id = pol.id
    old = move(PROPOSAL_TRANSITIONS, p, "ISSUED")
    history(s, p.id, old, "ISSUED", "system")
    history(s, pol.id, None, "ACTIVE", "system", "Issued")
    await s.flush()
    emit(s, "policy.policy.issued.v1", _policy_event(pol, await s.get(CustomerRef, pol.customer_id)), aggregate_id=pol.id, subject=f"policy/{pol.policy_no}")


async def on_instalment_overdue(s: AsyncSession, e: dict) -> None:
    pol = await s.get(Policy, e["data"].get("policy_id", ""))
    if not pol or pol.status not in ("ACTIVE", "GRACE"):
        return
    days = int(e["data"].get("days_overdue", 0))
    new = "LAPSED" if days > settings.GRACE_DAYS else "GRACE"
    if new == pol.status:
        return
    old = move(POLICY_TRANSITIONS, pol, new)
    history(s, pol.id, old, new, "system", f"Instalment overdue {days} days")
    if new == "LAPSED":
        emit(s, "policy.policy.lapsed.v1", _policy_event(pol, await s.get(CustomerRef, pol.customer_id)), aggregate_id=pol.id)


async def on_customer(s: AsyncSession, e: dict) -> None:
    d_ = e["data"]
    uid = d_.get("user_id")
    if not uid:
        return
    c = await s.get(CustomerRef, uid) or CustomerRef(user_id=uid)
    if "first_name" in d_:
        c.name = f"{d_.get('first_name', '')} {d_.get('last_name', '')}".strip()
    if d_.get("email"):
        c.email = d_["email"]
    if e["type"].endswith("kyc.verified.v1"):
        c.kyc_status = "VERIFIED"
    s.add(c)


async def on_quote_accepted(s: AsyncSession, e: dict) -> None:
    return None  # proposal creation is customer-driven (POST /v1/policies); event kept for analytics/traceability


async def on_refund(s: AsyncSession, e: dict) -> None:
    return None


async def seed(rt: Runtime) -> None:
    async with get_database().sessionmaker() as s:
        for p in PRODUCTS:
            if await s.get(Product, p["code"]) is None:
                s.add(Product(code=p["code"], line=p["line"], name=p["name"], summary=p["summary"],
                              coverages=[{"code": c, "name": n, "mandatory": m} for c, n, m in p["coverages"]], riders=p["riders"],
                              risk_schema=p["risk_schema"], si_min=Decimal(p["si"][0]), si_max=Decimal(p["si"][1]), si_label=p["si_label"],
                              claim_types=p["claim_types"], claim_docs=p["claim_docs"], exclusions=p["exclusions"], waiting=p.get("waiting")))
        await s.commit()


async def lifecycle_job(rt: Runtime, stop: asyncio.Event) -> None:
    """Daily-ish job: renewal notices (T-30) and expiry. Runs every 10 minutes; idempotent."""
    while not stop.is_set():
        try:
            async with get_database().sessionmaker() as s, s.begin():
                today = date.today()
                due = (await s.execute(select(Policy).where(Policy.status == "ACTIVE", Policy.renewal_notice_sent.is_(False),
                                                            Policy.end_date <= today + timedelta(days=settings.RENEWAL_NOTICE_DAYS)))).scalars().all()
                for p in due:
                    p.renewal_notice_sent = True
                    emit(s, "policy.policy.renewal_due.v1", {**_policy_event(p, await s.get(CustomerRef, p.customer_id)), "due_date": p.end_date.isoformat(),
                         "renewal_quote_id": ""}, aggregate_id=p.id)
                for p in (await s.execute(select(Policy).where(Policy.status == "ACTIVE", Policy.end_date < today))).scalars():
                    p.status = "EXPIRED"
                    history(s, p.id, "ACTIVE", "EXPIRED", "system")
        except Exception:
            log.exception("lifecycle job failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=600)
        except TimeoutError:
            pass


app = create_service_app(settings, title="Policy Service", routers=[router], startup=[seed], background=[lifecycle_job], handlers={
    "payment.payment.succeeded.v1": on_payment_succeeded,
    "payment.instalment.overdue.v1": on_instalment_overdue,
    "customer.customer.created.v1": on_customer,
    "customer.customer.updated.v1": on_customer,
    "customer.kyc.verified.v1": on_customer,
    "identity.user.registered.v1": on_customer,
    "quote.quote.accepted.v1": on_quote_accepted,
})
