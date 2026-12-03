"""claims-service: FNOL, required documents, triage & fraud scoring, assessment, authority-limited decisions, settlement."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from insurasafe_common.app import create_service_app
from insurasafe_common.catalog import by_code
from insurasafe_common.db import Base, JSONType, TimestampMixin, get_session
from insurasafe_common.errors import ApiError, conflict, forbidden, not_found, unprocessable
from insurasafe_common.events import emit
from insurasafe_common.ids import d, money, new_id, q2, utcnow
from insurasafe_common.security import CurrentUser, require_roles
from insurasafe_common.settings import ServiceSettings
from insurasafe_common.web import decode_cursor, idempotent, page
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import BigInteger, Date, DateTime, Integer, Numeric, String, Text, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column


class Settings(ServiceSettings):
    APP_NAME: str = "claims-service"
    PORT: int = 8007
    DATABASE_URL: str = "postgresql+asyncpg://insurasafe:insurasafe@localhost:5432/claims_db"
    ADJUSTER_LIMIT: Decimal = Decimal(200000)   # CR-07 — TBD by business
    MANAGER_LIMIT: Decimal = Decimal(2000000)
    FAST_TRACK_LIMIT: Decimal = Decimal(50000)
    SLA_DAYS: int = 30


settings = Settings()
TERMINAL = {"APPROVED", "PARTIALLY_APPROVED", "REJECTED", "SETTLED", "WITHDRAWN", "CLOSED"}
REASON_CODES = {"WAITING_PERIOD", "PED_NOT_DISCLOSED", "EXCLUDED_PERIL", "OUTSIDE_TERRITORY", "POLICY_LAPSED", "DOCS_INSUFFICIENT", "NON_DISCLOSURE",
                "DRUNK_DRIVING", "INVALID_LICENSE", "WEAR_AND_TEAR", "CONSEQUENTIAL_LOSS", "FRAUD_SUSPECTED", "SUB_LIMIT_APPLIED",
                "DEDUCTIBLE_APPLIED", "DEPRECIATION_APPLIED", "COVERED", "ADMISSIBLE"}


class PolicyRef(Base):
    __tablename__ = "policy_refs"
    policy_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    policy_no: Mapped[str] = mapped_column(String(24), index=True)
    customer_id: Mapped[str] = mapped_column(String(40), index=True)
    product_code: Mapped[str] = mapped_column(String(20))
    product_name: Mapped[str] = mapped_column(String(120), default="")
    line: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(12))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    sum_insured: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    remaining_si: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3))
    lapsed_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class Claim(TimestampMixin, Base):
    __tablename__ = "claims"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    claim_no: Mapped[str] = mapped_column(String(20), unique=True)
    policy_id: Mapped[str] = mapped_column(String(40), index=True)
    policy_no: Mapped[str] = mapped_column(String(24))
    customer_id: Mapped[str] = mapped_column(String(40), index=True)
    product_code: Mapped[str] = mapped_column(String(20))
    claim_type: Mapped[str] = mapped_column(String(40))
    loss_date: Mapped[date] = mapped_column(Date)
    loss_location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    description: Mapped[str] = mapped_column(Text)
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(24), index=True)
    amount_claimed: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    amount_assessed: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    amount_approved: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(3))
    items: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    required_documents: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    flags: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    reason_codes: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    assigned_to: Mapped[str | None] = mapped_column(String(40), nullable=True)
    fraud_score: Mapped[int] = mapped_column(Integer, default=0)
    route: Mapped[str] = mapped_column(String(12), default="STANDARD")
    sla_due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    assessment: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    pending_decision: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(40), nullable=True)
    second_approver: Mapped[str | None] = mapped_column(String(40), nullable=True)
    payout_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    extra: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)


class ClaimHistory(Base):
    __tablename__ = "claim_status_history"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    claim_id: Mapped[str] = mapped_column(String(40), index=True)
    from_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    to_status: Mapped[str] = mapped_column(String(24))
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_id: Mapped[str] = mapped_column(String(60))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ClaimNoSeq(Base):
    __tablename__ = "claim_no_seq"
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last: Mapped[int] = mapped_column(Integer, default=0)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ClaimItem(Strict):
    coverage_code: str
    description: str = ""
    amount: str


class ClaimRequest(Strict):
    policy_id: str
    claim_type: str
    loss_date: date
    loss_location: str | None = Field(default=None, max_length=200)
    description: str = Field(min_length=20, max_length=5000)
    amount_claimed: str = Field(pattern=r"^\d{1,12}(\.\d{1,2})?$")
    items: list[ClaimItem] = []
    police_report_no: str | None = None
    hospital_name: str | None = None


class AttachDocument(Strict):
    document_id: str
    category: str


class WithdrawRequest(Strict):
    reason: str = Field(min_length=3)


class AssignRequest(Strict):
    adjuster_id: str


class Deduction(Strict):
    code: str
    amount: str
    reason: str = ""


class Assessment(Strict):
    assessed_amount: str = Field(pattern=r"^\d{1,12}(\.\d{1,2})?$")
    deductions: list[Deduction] = []
    notes: str | None = None
    reserve_amount: str | None = None


class ClaimDecision(Strict):
    decision: Literal["APPROVE", "PARTIAL", "REJECT"]
    amount: str | None = None
    reason_codes: list[str] = Field(min_length=1)
    notes: str | None = Field(default=None, max_length=2000)


def out(c: Claim) -> dict:
    return {"id": c.id, "claim_no": c.claim_no, "policy_id": c.policy_id, "policy_no": c.policy_no, "customer_id": c.customer_id,
            "product_code": c.product_code, "claim_type": c.claim_type, "status": c.status, "loss_date": c.loss_date,
            "loss_location": c.loss_location, "description": c.description, "amount_claimed": money(c.amount_claimed, c.currency),
            "amount_assessed": money(c.amount_assessed, c.currency) if c.amount_assessed is not None else None,
            "amount_approved": money(c.amount_approved, c.currency) if c.amount_approved is not None else None,
            "required_documents": c.required_documents, "flags": c.flags, "reason_codes": c.reason_codes, "assigned_to": c.assigned_to,
            "fraud_score": c.fraud_score, "route": c.route, "sla_due_at": c.sla_due_at, "assessment": c.assessment,
            "pending_second_approval": c.pending_decision is not None, "payout_id": c.payout_id, "items": c.items, "created_at": c.created_at}


router = APIRouter(tags=["Claims"])
Session = Annotated[AsyncSession, Depends(get_session)]


def hist(s: AsyncSession, c: Claim, new: str, actor: str, note: str | None = None) -> None:
    s.add(ClaimHistory(claim_id=c.id, from_status=c.status, to_status=new, note=note, actor_id=actor))
    c.status = new


def triage(c: Claim, pol: PolicyRef, prior_claims: int, late_days: int) -> None:
    score, flags = 0, list(c.flags)
    if (c.loss_date - pol.start_date).days < 30:
        score += 25
        flags.append("EARLY_CLAIM")
    if prior_claims >= 1:
        score += 20 * prior_claims
        flags.append("MULTIPLE_CLAIMS_12M")
    if pol.sum_insured and c.amount_claimed > pol.sum_insured * Decimal("0.8"):
        score += 20
        flags.append("AMOUNT_NEAR_SI")
    if late_days > 0:
        score += 10
        flags.append("LATE_INTIMATION")
    c.fraud_score, c.flags = min(score, 100), sorted(set(flags))
    c.route = "SIU" if score >= 60 else ("FAST_TRACK" if score < 20 and c.amount_claimed <= settings.FAST_TRACK_LIMIT else "STANDARD")


async def _next_no(s: AsyncSession) -> str:
    yr = date.today().year
    seq = await s.get(ClaimNoSeq, yr, with_for_update=True)
    if seq is None:
        seq = ClaimNoSeq(year=yr, last=0)
        s.add(seq)
    seq.last += 1
    return f"CLM-{yr}-{seq.last:07d}"


@router.post("/v1/claims", status_code=201)
async def submit(body: ClaimRequest, request: Request, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER"))):
    async def run() -> dict:
        pol = await s.get(PolicyRef, body.policy_id)
        if pol is None:
            pol = (await s.execute(select(PolicyRef).where(PolicyRef.policy_no == body.policy_id))).scalar_one_or_none()
        if not pol or pol.customer_id != user.sub:
            raise not_found("policy")
        if body.loss_date > date.today():
            raise unprocessable("LOSS_DATE_IN_FUTURE", "Loss date cannot be in the future")
        if not pol.start_date <= body.loss_date <= pol.end_date:
            raise unprocessable("CLAIM_OUTSIDE_COVER_PERIOD", f"Loss date must be between {pol.start_date} and {pol.end_date}")
        if pol.status not in ("ACTIVE", "GRACE", "EXPIRED") or (pol.lapsed_on and body.loss_date >= pol.lapsed_on):
            raise unprocessable("POLICY_NOT_IN_FORCE", f"Policy is {pol.status}")
        prod = by_code(pol.product_code) or {}
        if prod and body.claim_type not in prod["claim_types"]:
            raise unprocessable("CLAIM_TYPE_NOT_COVERED", f"Claim type must be one of {', '.join(prod['claim_types'])}")
        dup = (await s.execute(select(Claim).where(Claim.policy_id == pol.policy_id, Claim.loss_date == body.loss_date, Claim.claim_type == body.claim_type,
                                                   Claim.status.notin_(["REJECTED", "WITHDRAWN", "CLOSED"])))).scalar_one_or_none()
        if dup:
            raise conflict("DUPLICATE_RESOURCE", f"An open claim {dup.claim_no} already exists for this loss")  # CR-10
        amt = q2(body.amount_claimed)
        flags = []
        if amt > pol.remaining_si:
            flags.append("EXCEEDS_REMAINING_SI")
        w = prod.get("waiting")
        if w and (body.loss_date - pol.start_date).days < w["initial_days"] and "accident" not in body.description.lower():
            flags.append("WAITING_PERIOD")
        intimation_limit = 7 if pol.line == "MOTOR" else 30
        late = (date.today() - body.loss_date).days - intimation_limit
        c = Claim(id=new_id("clm"), claim_no=await _next_no(s), policy_id=pol.policy_id, policy_no=pol.policy_no, customer_id=user.sub,
                  product_code=pol.product_code, claim_type=body.claim_type, loss_date=body.loss_date, loss_location=body.loss_location,
                  description=body.description, reported_at=utcnow(), status="SUBMITTED", amount_claimed=amt, currency=pol.currency,
                  items=[i.model_dump() for i in body.items], flags=flags,
                  required_documents=[{"category": cat, "received": False, "document_ids": []} for cat in prod.get("claim_docs", ["CLAIM_FORM"])],
                  sla_due_at=utcnow() + timedelta(days=settings.SLA_DAYS),
                  extra={"police_report_no": body.police_report_no, "hospital_name": body.hospital_name})
        s.add(c)
        s.add(ClaimHistory(claim_id=c.id, from_status=None, to_status="SUBMITTED", actor_id=user.sub))
        prior = len((await s.execute(select(Claim.id).where(Claim.policy_id == pol.policy_id, Claim.created_at >= utcnow() - timedelta(days=365)))).all())
        triage(c, pol, prior, late)
        hist(s, c, "DOCS_PENDING", "system", "Awaiting required documents")
        emit(s, "claims.claim.submitted.v1", {"claim_id": c.id, "claim_no": c.claim_no, "policy_id": c.policy_id, "policy_no": c.policy_no,
             "customer_id": c.customer_id, "claim_type": c.claim_type, "amount_claimed": f"{amt:.2f}", "currency": c.currency,
             "product_code": c.product_code}, aggregate_id=c.id, actor_id=user.sub)
        emit(s, "claims.claim.triaged.v1", {"claim_id": c.id, "claim_no": c.claim_no, "customer_id": c.customer_id, "fraud_score": c.fraud_score,
             "route": c.route, "flags": c.flags, "amount_claimed": f"{amt:.2f}"}, aggregate_id=c.id)
        await s.commit()
        return out(c)

    return await idempotent(request, user.sub, 201, run)


async def _claim(s: AsyncSession, claim_id: str, user: CurrentUser, lock: bool = False) -> Claim:
    c = await s.get(Claim, claim_id, with_for_update=lock)
    if c is None:
        c = (await s.execute(select(Claim).where(Claim.claim_no == claim_id))).scalar_one_or_none()
    if not c or (not user.is_staff and c.customer_id != user.sub):
        raise not_found("claim")  # AC-CLM-06
    return c


@router.get("/v1/claims")
async def list_claims(s: Session, status: str | None = None, limit: int = Query(20, ge=1, le=100), cursor: str | None = None,
                      user: CurrentUser = Depends(require_roles("CUSTOMER"))) -> dict:
    off = decode_cursor(cursor)
    stmt = select(Claim).where(Claim.customer_id == user.sub).order_by(Claim.created_at.desc())
    if status:
        stmt = stmt.where(Claim.status == status)
    rows = (await s.execute(stmt.offset(off).limit(limit + 1))).scalars().all()
    return page([out(c) for c in rows[:limit]], off, limit, len(rows) > limit)


@router.get("/v1/claims/{claim_id}")
async def get_claim(claim_id: str, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER", "CLAIMS_ADJUSTER", "CLAIMS_MANAGER", "SUPPORT", "ADMIN", "FINANCE"))) -> dict:
    return out(await _claim(s, claim_id, user))


def _mark_doc(c: Claim, doc_id: str, category: str) -> None:
    docs = [dict(x) for x in c.required_documents]
    hit = next((x for x in docs if x["category"] == category), None)
    if hit is None:
        docs.append({"category": category, "received": True, "document_ids": [doc_id]})
    else:
        hit["received"] = True
        hit["document_ids"] = sorted(set(hit.get("document_ids", []) + [doc_id]))
    c.required_documents = docs


@router.post("/v1/claims/{claim_id}/documents")
async def attach(claim_id: str, body: AttachDocument, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER", "CLAIMS_ADJUSTER"))) -> dict:
    c = await _claim(s, claim_id, user, lock=True)
    if c.status in TERMINAL:
        raise conflict("STATE_CONFLICT", f"Claim is {c.status}")
    _mark_doc(c, body.document_id, body.category)
    if c.status == "DOCS_PENDING" and all(x["received"] for x in c.required_documents):
        hist(s, c, "UNDER_REVIEW", user.sub, "All required documents received")
    await s.commit()
    return out(c)


@router.post("/v1/claims/{claim_id}/withdraw")
async def withdraw(claim_id: str, body: WithdrawRequest, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER"))) -> dict:
    c = await _claim(s, claim_id, user, lock=True)
    if c.status in TERMINAL:
        raise conflict("STATE_CONFLICT", f"Claim is {c.status}")
    hist(s, c, "WITHDRAWN", user.sub, body.reason)
    emit(s, "claims.claim.withdrawn.v1", {"claim_id": c.id, "claim_no": c.claim_no, "customer_id": c.customer_id}, aggregate_id=c.id, actor_id=user.sub)
    await s.commit()
    return out(c)


@router.get("/v1/claims/{claim_id}/timeline")
async def timeline(claim_id: str, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER", "CLAIMS_ADJUSTER", "CLAIMS_MANAGER", "SUPPORT"))) -> list[dict]:
    c = await _claim(s, claim_id, user)
    rows = (await s.execute(select(ClaimHistory).where(ClaimHistory.claim_id == c.id).order_by(ClaimHistory.id))).scalars()
    return [{"at": r.at, "from_status": r.from_status, "to_status": r.to_status, "note": r.note} for r in rows]


STAFF = require_roles("CLAIMS_ADJUSTER", "CLAIMS_MANAGER")


@router.get("/v1/admin/claims/queue")
async def queue(s: Session, route: str | None = None, assigned_to: str | None = None, status: str | None = None,
                limit: int = Query(50, ge=1, le=100), cursor: str | None = None, _: CurrentUser = Depends(require_roles("CLAIMS_ADJUSTER", "CLAIMS_MANAGER", "ADMIN", "FINANCE"))) -> dict:
    off = decode_cursor(cursor)
    stmt = select(Claim).order_by(Claim.sla_due_at)
    stmt = stmt.where(Claim.status == status) if status else stmt.where(Claim.status.notin_(["SETTLED", "REJECTED", "WITHDRAWN", "CLOSED"]))
    if route:
        stmt = stmt.where(Claim.route == route)
    if assigned_to:
        stmt = stmt.where(Claim.assigned_to == assigned_to)
    rows = (await s.execute(stmt.offset(off).limit(limit + 1))).scalars().all()
    return page([out(c) for c in rows[:limit]], off, limit, len(rows) > limit)


@router.post("/v1/admin/claims/{claim_id}/assign")
async def assign(claim_id: str, body: AssignRequest, s: Session, user: CurrentUser = Depends(require_roles("CLAIMS_MANAGER"))) -> dict:
    c = await _claim(s, claim_id, user, lock=True)
    if c.status in TERMINAL:
        raise conflict("STATE_CONFLICT", f"Claim is {c.status}")
    c.assigned_to = body.adjuster_id
    emit(s, "claims.claim.assigned.v1", {"claim_id": c.id, "claim_no": c.claim_no, "customer_id": c.customer_id, "adjuster_id": body.adjuster_id},
         aggregate_id=c.id, actor_id=user.sub)
    await s.commit()
    return out(c)


@router.post("/v1/admin/claims/{claim_id}/assessment")
async def assess(claim_id: str, body: Assessment, s: Session, user: CurrentUser = Depends(STAFF)) -> dict:
    c = await _claim(s, claim_id, user, lock=True)
    if c.status not in ("DOCS_PENDING", "UNDER_REVIEW", "ASSESSED", "REOPENED"):
        raise conflict("STATE_CONFLICT", f"Claim is {c.status}")
    ded = sum((d(x.amount) for x in body.deductions), Decimal(0))
    net = q2(d(body.assessed_amount) - ded)
    if net < 0:
        raise unprocessable("ASSESSMENT_INVALID", "Deductions exceed assessed amount")
    c.amount_assessed = net
    c.assessment = {"assessed_amount": body.assessed_amount, "deductions": [x.model_dump() for x in body.deductions], "net_payable": f"{net:.2f}",
                    "notes": body.notes, "reserve": body.reserve_amount or f"{net:.2f}", "assessor_id": user.sub, "at": utcnow().isoformat()}
    if c.status != "ASSESSED":
        hist(s, c, "ASSESSED", user.sub, f"Net payable {net}")
    await s.commit()
    return out(c)


def _limit_for(user: CurrentUser) -> Decimal:
    return settings.MANAGER_LIMIT if user.has("CLAIMS_MANAGER") else settings.ADJUSTER_LIMIT


@router.post("/v1/admin/claims/{claim_id}/decision")
async def decide(claim_id: str, body: ClaimDecision, s: Session, user: CurrentUser = Depends(STAFF)) -> dict:
    c = await _claim(s, claim_id, user, lock=True)
    if c.status in TERMINAL:
        raise conflict("STATE_CONFLICT", f"Claim is {c.status}")
    if c.customer_id == user.sub:
        raise forbidden("FORBIDDEN_CONFLICT_OF_INTEREST", "You cannot decide your own claim")
    bad = [r for r in body.reason_codes if r not in REASON_CODES]
    if bad:
        raise unprocessable("REASON_CODE_UNKNOWN", f"Unknown reason codes: {', '.join(bad)}")
    if c.route == "SIU" and not user.has("CLAIMS_MANAGER"):
        raise forbidden("SIU_REQUIRES_MANAGER", "SIU-routed claims must be decided by a claims manager")
    if body.decision == "REJECT":
        hist(s, c, "REJECTED", user.sub, body.notes)
        c.reason_codes, c.decided_by, c.amount_approved = body.reason_codes, user.sub, Decimal(0)
        emit(s, "claims.claim.rejected.v1", {"claim_id": c.id, "claim_no": c.claim_no, "policy_no": c.policy_no, "customer_id": c.customer_id,
             "reason_codes": body.reason_codes, "notes": body.notes, "currency": c.currency}, aggregate_id=c.id, actor_id=user.sub)
        await s.commit()
        return out(c)
    if c.status != "ASSESSED" or c.amount_assessed is None:
        raise conflict("ASSESSMENT_REQUIRED", "Record an assessment before approving")
    amount = q2(body.amount) if body.amount else c.amount_assessed
    pol = await s.get(PolicyRef, c.policy_id)
    if amount > c.amount_claimed or (pol and amount > pol.remaining_si):
        raise unprocessable("AMOUNT_EXCEEDS_LIMIT", "Approved amount exceeds claimed amount or remaining sum insured")
    if amount > _limit_for(user) or amount > settings.MANAGER_LIMIT:
        pend = c.pending_decision
        if pend is None or pend["by"] == user.sub or not user.has("CLAIMS_MANAGER"):
            c.pending_decision = {"by": user.sub, "decision": body.decision, "amount": f"{amount:.2f}", "reason_codes": body.reason_codes, "at": utcnow().isoformat()}
            s.add(ClaimHistory(claim_id=c.id, from_status=c.status, to_status=c.status, note="Awaiting second approval (above authority)", actor_id=user.sub))
            await s.commit()
            return out(c)
        c.second_approver = user.sub
        user_first = pend["by"]
    else:
        user_first = user.sub
    new = "APPROVED" if body.decision == "APPROVE" and amount == c.amount_claimed else "PARTIALLY_APPROVED"
    hist(s, c, new, user.sub, body.notes)
    c.amount_approved, c.reason_codes, c.decided_by, c.pending_decision = amount, body.reason_codes, user_first, None
    if pol and pol.line in ("HEALTH", "PERSONAL_ACCIDENT"):
        pol.remaining_si = max(pol.remaining_si - amount, Decimal(0))  # CR-12
    emit(s, "claims.claim.approved.v1", {"claim_id": c.id, "claim_no": c.claim_no, "policy_no": c.policy_no, "customer_id": c.customer_id,
         "amount_claimed": f"{c.amount_claimed:.2f}", "amount_approved": f"{amount:.2f}", "currency": c.currency, "reason_codes": body.reason_codes,
         "decision": new}, aggregate_id=c.id, actor_id=user.sub)
    await s.commit()
    return out(c)


# ------------------------------------------------------------------ events
async def on_policy(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    t = e["type"]
    ref = await s.get(PolicyRef, dt["policy_id"])
    if t.endswith("issued.v1") or t.endswith("endorsed.v1"):
        if ref is None:
            ref = PolicyRef(policy_id=dt["policy_id"], remaining_si=d(dt["sum_insured"]))
            s.add(ref)
        elif t.endswith("endorsed.v1"):
            ref.remaining_si += d(dt["sum_insured"]) - ref.sum_insured
        ref.policy_no, ref.customer_id, ref.product_code, ref.product_name = dt["policy_no"], dt["customer_id"], dt["product_code"], dt.get("product_name", "")
        ref.line, ref.status, ref.currency = dt["line"], dt.get("status", "ACTIVE"), dt["currency"]
        ref.start_date, ref.end_date = date.fromisoformat(dt["start_date"]), date.fromisoformat(dt["end_date"])
        ref.sum_insured = d(dt["sum_insured"])
    elif ref is not None:
        if t.endswith("cancelled.v1"):
            ref.status = "CANCELLED"
            ref.end_date = min(ref.end_date, date.fromisoformat(dt["effective_date"]))
        elif t.endswith("lapsed.v1"):
            ref.status, ref.lapsed_on = "LAPSED", date.today()


async def on_payout(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    c = await s.get(Claim, dt["claim_id"])
    if not c or c.status not in ("APPROVED", "PARTIALLY_APPROVED"):
        return
    c.payout_id = dt["payout_id"]
    hist(s, c, "SETTLED", "system", f"Payout {dt['payout_id']}")
    emit(s, "claims.claim.settled.v1", {"claim_id": c.id, "claim_no": c.claim_no, "policy_no": c.policy_no, "customer_id": c.customer_id,
         "payout_id": dt["payout_id"], "amount": dt["amount"], "currency": c.currency}, aggregate_id=c.id)


async def on_document(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    if dt.get("entity_type") != "CLAIM" or not dt.get("entity_id"):
        return
    c = await s.get(Claim, dt["entity_id"])
    if not c or c.status in TERMINAL or dt.get("owner_id") != c.customer_id and dt.get("source") != "STAFF":
        return
    if dt.get("doc_type") == "CLAIM_LETTER":
        return
    _mark_doc(c, dt["doc_id"], dt.get("category") or "OTHER")
    if c.status == "DOCS_PENDING" and all(x["received"] for x in c.required_documents):
        hist(s, c, "UNDER_REVIEW", "system", "All required documents received")


app = create_service_app(settings, title="Claims Service", routers=[router], handlers={
    "policy.policy.issued.v1": on_policy, "policy.policy.endorsed.v1": on_policy, "policy.policy.cancelled.v1": on_policy,
    "policy.policy.lapsed.v1": on_policy, "payment.payout.completed.v1": on_payout, "document.document.stored.v1": on_document,
})
_ = (Text, Field, ApiError)
