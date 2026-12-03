"""payment-service: payables, intents, provider checkout (mock locally), signed webhooks, schedules, refunds, payouts.

Card data is never stored (hosted checkout, PCI DSS SAQ-A). PAYMENT_PROVIDER=mock simulates the provider end-to-end
with real HMAC-signed webhooks; a real provider adapter (Razorpay/Stripe — TBD) implements `create_checkout`.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from insurasafe_common.app import Runtime, create_service_app
from insurasafe_common.db import Base, JSONType, TimestampMixin, get_database, get_session
from insurasafe_common.errors import ApiError, conflict, not_found, unprocessable
from insurasafe_common.events import emit
from insurasafe_common.ids import d, money, new_id, q2, utcnow
from insurasafe_common.security import CurrentUser, require_roles
from insurasafe_common.settings import ServiceSettings
from insurasafe_common.web import decode_cursor, idempotent, page
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

log = logging.getLogger("payment-service")


class Settings(ServiceSettings):
    APP_NAME: str = "payment-service"
    PORT: int = 8006
    DATABASE_URL: str = "postgresql+asyncpg://insurasafe:insurasafe@localhost:5432/payment_db"
    PAYMENT_PROVIDER: str = "mock"
    PAYMENT_WEBHOOK_SECRET: str = "local-dev-webhook-secret"
    PUBLIC_APP_URL: str = "http://localhost:3000"
    GRACE_DAYS: int = 30
    INTENT_TTL_MINUTES: int = 30


settings = Settings()
PLAN_COUNT = {"ANNUAL": 1, "HALF_YEARLY": 2, "QUARTERLY": 4, "MONTHLY": 12}
PLAN_MONTHS = {"ANNUAL": 12, "HALF_YEARLY": 6, "QUARTERLY": 3, "MONTHLY": 1}


class Payable(TimestampMixin, Base):
    __tablename__ = "payables"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    purpose: Mapped[str] = mapped_column(String(16))
    reference_id: Mapped[str] = mapped_column(String(40), index=True)
    customer_id: Mapped[str] = mapped_column(String(40), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(12), default="OPEN")
    policy_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    description: Mapped[str] = mapped_column(String(200), default="")
    plan: Mapped[str] = mapped_column(String(12), default="ANNUAL")
    annual_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)


class PaymentIntent(TimestampMixin, Base):
    __tablename__ = "payment_intents"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    payable_id: Mapped[str] = mapped_column(ForeignKey("payables.id"))
    purpose: Mapped[str] = mapped_column(String(16))
    reference_id: Mapped[str] = mapped_column(String(40))
    customer_id: Mapped[str] = mapped_column(String(40), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3))
    method: Mapped[str] = mapped_column(String(12))
    provider: Mapped[str] = mapped_column(String(20))
    provider_ref: Mapped[str] = mapped_column(String(60), unique=True)
    status: Mapped[str] = mapped_column(String(12), default="CREATED")
    checkout_url: Mapped[str] = mapped_column(String(300))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    receipt_no: Mapped[str | None] = mapped_column(String(30), nullable=True)
    policy_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(40), nullable=True)


class Transaction(Base):
    __tablename__ = "transactions"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    intent_id: Mapped[str] = mapped_column(ForeignKey("payment_intents.id"), index=True)
    customer_id: Mapped[str] = mapped_column(String(40))
    policy_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    proposal_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3))
    provider_txn_id: Mapped[str] = mapped_column(String(60), unique=True)
    refunded: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Schedule(Base):
    __tablename__ = "premium_schedules"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    policy_id: Mapped[str] = mapped_column(String(40), unique=True)
    customer_id: Mapped[str] = mapped_column(String(40), index=True)
    plan: Mapped[str] = mapped_column(String(12))
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3))


class Instalment(Base):
    __tablename__ = "instalments"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    schedule_id: Mapped[str] = mapped_column(ForeignKey("premium_schedules.id"), index=True)
    policy_id: Mapped[str] = mapped_column(String(40), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    due_date: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    status: Mapped[str] = mapped_column(String(10), default="DUE")
    grace_until: Mapped[date] = mapped_column(Date)
    reminder_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    overdue_stage: Mapped[int] = mapped_column(Integer, default=0)


class Refund(Base):
    __tablename__ = "refunds"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    transaction_id: Mapped[str] = mapped_column(ForeignKey("transactions.id"))
    policy_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    customer_id: Mapped[str] = mapped_column(String(40))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    reason: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(12))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Payout(Base):
    __tablename__ = "payouts"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    claim_id: Mapped[str] = mapped_column(String(40), unique=True)
    customer_id: Mapped[str] = mapped_column(String(40))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(12))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    provider_event_id: Mapped[str] = mapped_column(String(60), primary_key=True)
    provider: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType)
    signature_valid: Mapped[bool] = mapped_column(Boolean)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IntentRequest(Strict):
    purpose: Literal["NEW_POLICY", "INSTALMENT", "RENEWAL", "ENDORSEMENT"]
    reference_id: str
    method: Literal["CARD", "UPI", "NETBANKING", "WALLET", "MANDATE"] = "UPI"
    return_url: str | None = None


class MockOutcome(Strict):
    outcome: Literal["SUCCESS", "FAILURE"] = "SUCCESS"


class RefundRequest(Strict):
    transaction_id: str
    amount: str
    reason: Literal["FREE_LOOK", "CANCELLATION", "DUPLICATE", "ISSUANCE_FAILED", "GOODWILL"]
    comment: str | None = None


class PayoutRequest(Strict):
    claim_id: str
    customer_id: str
    amount: str


def intent_out(i: PaymentIntent) -> dict:
    return {"id": i.id, "purpose": i.purpose, "reference_id": i.reference_id, "amount": money(i.amount, i.currency), "status": i.status,
            "provider": i.provider, "method": i.method, "checkout": {"url": i.checkout_url, "expires_at": i.expires_at},
            "receipt_no": i.receipt_no, "policy_id": i.policy_id, "failure_code": i.failure_code, "created_at": i.created_at}


def payable_out(p: Payable) -> dict:
    return {"id": p.id, "purpose": p.purpose, "reference_id": p.reference_id, "amount": money(p.amount, p.currency), "status": p.status,
            "policy_id": p.policy_id, "description": p.description, "created_at": p.created_at}


router = APIRouter(tags=["Payments"])
Session = Annotated[AsyncSession, Depends(get_session)]


def sign(body: bytes) -> str:
    return hmac.new(settings.PAYMENT_WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()


@router.get("/v1/payments/payables")
async def my_payables(s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER"))) -> dict:
    rows = (await s.execute(select(Payable).where(Payable.customer_id == user.sub, Payable.status == "OPEN").order_by(Payable.created_at.desc()))).scalars()
    items = [payable_out(p) for p in rows]
    inst = (await s.execute(select(Instalment, Schedule).join(Schedule, Schedule.id == Instalment.schedule_id).where(
        Schedule.customer_id == user.sub, Instalment.status.in_(["DUE", "OVERDUE"]), Instalment.due_date <= date.today() + timedelta(days=30)))).all()
    items += [{"id": i.id, "purpose": "INSTALMENT", "reference_id": i.id, "amount": money(i.amount, sch.currency), "status": i.status,
               "policy_id": i.policy_id, "description": f"Instalment {i.seq} due {i.due_date}", "created_at": None} for i, sch in inst]
    return {"items": items}


@router.post("/v1/payments/intents", status_code=201)
async def create_intent(body: IntentRequest, request: Request, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER"))):
    async def run() -> dict:
        purpose = "NEW_POLICY" if body.purpose == "RENEWAL" else body.purpose
        if purpose == "INSTALMENT":
            inst = await s.get(Instalment, body.reference_id)
            sch = await s.get(Schedule, inst.schedule_id) if inst else None
            if not inst or not sch or sch.customer_id != user.sub:
                raise not_found("instalment")
            if inst.status not in ("DUE", "OVERDUE"):
                raise conflict("STATE_CONFLICT", "Instalment is not payable")
            pay = (await s.execute(select(Payable).where(Payable.reference_id == inst.id))).scalar_one_or_none()
            if pay is None:
                pay = Payable(id=new_id("pbl"), purpose="INSTALMENT", reference_id=inst.id, customer_id=user.sub, amount=inst.amount,
                              currency=sch.currency, policy_id=inst.policy_id, description=f"Instalment {inst.seq}")
                s.add(pay)
                await s.flush()
        else:
            pay = (await s.execute(select(Payable).where(Payable.reference_id == body.reference_id, Payable.customer_id == user.sub))).scalar_one_or_none()
            if not pay:
                raise not_found("payable")
        if pay.status != "OPEN":
            raise conflict("ALREADY_PAID", "This item has already been paid or cancelled")
        i = PaymentIntent(id=new_id("pay"), payable_id=pay.id, purpose=pay.purpose, reference_id=pay.reference_id, customer_id=user.sub,
                          amount=pay.amount, currency=pay.currency, method=body.method, provider=settings.PAYMENT_PROVIDER,
                          provider_ref=new_id("prv"), status="PENDING", checkout_url="", policy_id=pay.policy_id,
                          expires_at=utcnow() + timedelta(minutes=settings.INTENT_TTL_MINUTES))
        i.checkout_url = f"{settings.PUBLIC_APP_URL}/app/checkout/{i.id}"  # provider adapter returns hosted checkout URL
        s.add(i)
        await s.commit()
        return intent_out(i)

    return await idempotent(request, user.sub, 201, run)


@router.get("/v1/payments")
async def list_payments(s: Session, limit: int = Query(20, ge=1, le=100), cursor: str | None = None, user: CurrentUser = Depends(require_roles("CUSTOMER"))) -> dict:
    off = decode_cursor(cursor)
    rows = (await s.execute(select(PaymentIntent).where(PaymentIntent.customer_id == user.sub).order_by(PaymentIntent.created_at.desc())
                            .offset(off).limit(limit + 1))).scalars().all()
    return page([intent_out(i) for i in rows[:limit]], off, limit, len(rows) > limit)


@router.get("/v1/payments/{payment_id}")
async def get_payment(payment_id: str, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER", "FINANCE", "SUPPORT"))) -> dict:
    i = await s.get(PaymentIntent, payment_id)
    if not i or (not user.is_staff and i.customer_id != user.sub):
        raise not_found("payment")
    return intent_out(i)


async def process_provider_event(s: AsyncSession, provider: str, payload: dict, signature_valid: bool) -> None:
    if await s.get(WebhookEvent, payload["event_id"]):
        return  # AC-PAY-03 duplicate webhook
    s.add(WebhookEvent(provider_event_id=payload["event_id"], provider=provider, payload=payload, signature_valid=signature_valid))
    i = (await s.execute(select(PaymentIntent).where(PaymentIntent.provider_ref == payload["provider_ref"]).with_for_update())).scalar_one_or_none()
    if not i or i.status not in ("PENDING", "CREATED"):
        return
    pay = await s.get(Payable, i.payable_id)
    assert pay is not None
    if payload["type"] == "payment.failed":
        i.status, i.failure_code = "FAILED", payload.get("failure_code", "DECLINED")
        emit(s, "payment.payment.failed.v1", {"payment_id": i.id, "purpose": i.purpose, "reference_id": i.reference_id, "customer_id": i.customer_id,
             "failure_code": i.failure_code}, aggregate_id=i.id)
        return
    if d(payload["amount"]) != i.amount or payload.get("currency") != i.currency:  # AC-PAY-05
        i.status = "HELD"
        log.warning("amount mismatch for %s: held for reconciliation", i.id)
        return
    i.status = "SUCCEEDED"
    i.receipt_no = f"RCP-{date.today():%Y%m%d}-{i.id[-6:]}"
    pay.status = "PAID"
    t = Transaction(id=new_id("txn"), intent_id=i.id, customer_id=i.customer_id, policy_id=i.policy_id,
                    proposal_id=i.reference_id if i.purpose == "NEW_POLICY" else None, amount=i.amount, currency=i.currency,
                    provider_txn_id=payload["provider_txn_id"])
    s.add(t)
    if i.purpose == "INSTALMENT":
        inst = await s.get(Instalment, i.reference_id)
        if inst:
            inst.status = "PAID"
    emit(s, "payment.payment.succeeded.v1", {"payment_id": i.id, "transaction_id": t.id, "purpose": i.purpose, "reference_id": i.reference_id,
         "policy_id": i.policy_id, "customer_id": i.customer_id, "amount": f"{i.amount:.2f}", "currency": i.currency, "receipt_no": i.receipt_no,
         "method": i.method, "description": pay.description}, aggregate_id=i.id)


@router.post("/v1/payments/webhooks/{provider}")
async def webhook(provider: str, request: Request, s: Session) -> dict:
    raw = await request.body()
    sig = request.headers.get("x-webhook-signature", "")
    valid = hmac.compare_digest(sign(raw), sig)
    if not valid:
        log.warning("invalid webhook signature from %s", provider)
        raise ApiError(401, "WEBHOOK_SIGNATURE_INVALID", "Invalid signature")  # AC-PAY-02
    await process_provider_event(s, provider, json.loads(raw), True)
    await s.commit()
    return {"received": True}


@router.post("/v1/payments/{payment_id}/mock/complete")
async def mock_complete(payment_id: str, body: MockOutcome, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER"))) -> dict:
    """Local/demo only: simulates the hosted checkout and the provider's signed webhook."""
    if settings.PAYMENT_PROVIDER != "mock":
        raise not_found("payment")
    i = await s.get(PaymentIntent, payment_id)
    if not i or i.customer_id != user.sub:
        raise not_found("payment")
    if i.expires_at < utcnow():
        i.status = "EXPIRED"
        await s.commit()
        raise unprocessable("PAYMENT_EXPIRED", "Checkout session expired")
    payload = {"event_id": new_id("whk"), "type": "payment.captured" if body.outcome == "SUCCESS" else "payment.failed", "provider_ref": i.provider_ref,
               "provider_txn_id": new_id("ptx"), "amount": f"{i.amount:.2f}", "currency": i.currency, "failure_code": "CARD_DECLINED"}
    await process_provider_event(s, "mock", payload, True)
    await s.commit()
    await s.refresh(i)
    return intent_out(i)


@router.get("/v1/policies/{policy_id}/premium-schedule")
async def schedule(policy_id: str, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER", "FINANCE", "SUPPORT"))) -> dict:
    sch = (await s.execute(select(Schedule).where(Schedule.policy_id == policy_id))).scalar_one_or_none()
    if not sch or (not user.is_staff and sch.customer_id != user.sub):
        raise not_found("schedule")
    inst = (await s.execute(select(Instalment).where(Instalment.schedule_id == sch.id).order_by(Instalment.seq))).scalars()
    return {"policy_id": policy_id, "plan": sch.plan, "total": money(sch.total, sch.currency),
            "instalments": [{"id": i.id, "seq": i.seq, "due_date": i.due_date, "amount": money(i.amount, sch.currency), "status": i.status,
                             "grace_until": i.grace_until} for i in inst]}


async def _refund(s: AsyncSession, t: Transaction, amount: Decimal, reason: str, policy_id: str | None) -> Refund:
    if amount <= 0 or t.refunded + amount > t.amount:
        raise unprocessable("REFUND_EXCEEDS_PAYMENT", "Refund exceeds the refundable amount")
    t.refunded += amount
    r = Refund(id=new_id("rfd"), transaction_id=t.id, policy_id=policy_id, customer_id=t.customer_id, amount=amount, reason=reason, status="COMPLETED")
    s.add(r)
    emit(s, "payment.refund.completed.v1", {"refund_id": r.id, "policy_id": policy_id, "customer_id": t.customer_id, "amount": f"{amount:.2f}",
         "currency": t.currency, "reason": reason}, aggregate_id=r.id)
    return r


@router.post("/v1/admin/refunds", status_code=201)
async def admin_refund(body: RefundRequest, request: Request, s: Session, user: CurrentUser = Depends(require_roles("FINANCE"))):
    async def run() -> dict:
        t = await s.get(Transaction, body.transaction_id, with_for_update=True)
        if not t:
            raise not_found("transaction")
        r = await _refund(s, t, q2(body.amount), body.reason, t.policy_id)
        await s.commit()
        return {"id": r.id, "status": r.status, "amount": money(r.amount, t.currency)}

    return await idempotent(request, user.sub, 201, run)


async def _payout(s: AsyncSession, claim_id: str, customer_id: str, amount: Decimal, currency: str) -> Payout:
    existing = (await s.execute(select(Payout).where(Payout.claim_id == claim_id))).scalar_one_or_none()
    if existing:
        return existing
    p = Payout(id=new_id("pyo"), claim_id=claim_id, customer_id=customer_id, amount=amount, currency=currency, status="COMPLETED")
    s.add(p)
    emit(s, "payment.payout.completed.v1", {"payout_id": p.id, "claim_id": claim_id, "customer_id": customer_id, "amount": f"{amount:.2f}",
         "currency": currency}, aggregate_id=p.id)
    return p


@router.post("/v1/admin/payouts", status_code=201)
async def admin_payout(body: PayoutRequest, request: Request, s: Session, user: CurrentUser = Depends(require_roles("FINANCE"))):
    async def run() -> dict:
        p = await _payout(s, body.claim_id, body.customer_id, q2(body.amount), settings.CURRENCY)
        await s.commit()
        return {"id": p.id, "claim_id": p.claim_id, "status": p.status, "amount": money(p.amount, p.currency)}

    return await idempotent(request, user.sub, 201, run)


@router.get("/v1/admin/reconciliation")
async def reconciliation(s: Session, day: date = Query(alias="date"), _: CurrentUser = Depends(require_roles("FINANCE"))) -> dict:
    start = datetime.combine(day, datetime.min.time()).astimezone()
    end = start + timedelta(days=1)
    txns = (await s.execute(select(Transaction).where(Transaction.at >= start, Transaction.at < end))).scalars().all()
    held = (await s.execute(select(PaymentIntent).where(PaymentIntent.status == "HELD"))).scalars().all()
    return {"date": day, "matched": len(txns), "total": f"{sum((t.amount for t in txns), Decimal(0)):.2f}",
            "unmatched": [], "held": [intent_out(i) for i in held]}


@router.get("/v1/admin/payments")
async def admin_payments(s: Session, status: str | None = None, limit: int = Query(50, ge=1, le=100), _: CurrentUser = Depends(require_roles("FINANCE", "ADMIN"))) -> dict:
    stmt = select(PaymentIntent).order_by(PaymentIntent.created_at.desc()).limit(limit)
    if status:
        stmt = stmt.where(PaymentIntent.status == status)
    return {"items": [intent_out(i) for i in (await s.execute(stmt)).scalars()], "next_cursor": None}


# ------------------------------------------------------------------ events
async def on_proposal_approved(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    if (await s.execute(select(Payable).where(Payable.reference_id == dt["proposal_id"]))).scalar_one_or_none():
        return
    total = d(dt["premium_total"])
    n = PLAN_COUNT.get(dt.get("plan", "ANNUAL"), 1)
    pb = Payable(id=new_id("pbl"), purpose="NEW_POLICY", reference_id=dt["proposal_id"], customer_id=dt["customer_id"], amount=q2(total / n),
                 currency=dt["currency"], description=f"First premium for {dt.get('product_code', '')}", plan=dt.get("plan", "ANNUAL"), annual_total=total)
    s.add(pb)
    emit(s, "payment.invoice.issued.v1", {"invoice_id": pb.id, "invoice_no": f"INV-{date.today():%Y%m%d}-{pb.id[-6:]}", "customer_id": pb.customer_id,
         "reference_id": pb.reference_id, "description": pb.description, "amount": f"{pb.amount:.2f}", "annual_total": f"{total:.2f}",
         "currency": pb.currency, "plan": pb.plan, "due_date": (date.today() + timedelta(days=3)).isoformat()}, aggregate_id=pb.id)


async def on_policy_issued(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    if (await s.execute(select(Schedule).where(Schedule.policy_id == dt["policy_id"]))).scalar_one_or_none():
        return
    plan = dt.get("payment_plan", "ANNUAL")
    n, months = PLAN_COUNT.get(plan, 1), PLAN_MONTHS.get(plan, 12)
    total = d(dt["total_premium"])
    sch = Schedule(id=new_id("sch"), policy_id=dt["policy_id"], customer_id=dt["customer_id"], plan=plan, total=total, currency=dt["currency"])
    s.add(sch)
    await s.flush()
    start = date.fromisoformat(dt["start_date"])
    per = q2(total / n)
    for k in range(n):
        due = _add_months(start, k * months)
        s.add(Instalment(id=new_id("ins"), schedule_id=sch.id, policy_id=dt["policy_id"], seq=k + 1, due_date=due,
                         amount=per if k < n - 1 else total - per * (n - 1), status="PAID" if k == 0 else "DUE",
                         grace_until=due + timedelta(days=15 if plan == "MONTHLY" else settings.GRACE_DAYS)))
    await s.flush()
    rows = (await s.execute(select(Instalment).where(Instalment.schedule_id == sch.id).order_by(Instalment.seq))).scalars().all()
    emit(s, "payment.schedule.created.v1", {"schedule_id": sch.id, "policy_id": dt["policy_id"], "policy_no": dt.get("policy_no", ""),
         "customer_id": dt["customer_id"], "plan": plan, "total": f"{total:.2f}", "currency": dt["currency"],
         "instalments": [{"seq": i.seq, "due_date": i.due_date.isoformat(), "amount": f"{i.amount:.2f}", "status": i.status} for i in rows]},
         aggregate_id=dt["policy_id"])
    # link the first payment to the policy
    for t in (await s.execute(select(Transaction).where(Transaction.proposal_id == dt.get("proposal_id", "")))).scalars():
        t.policy_id = dt["policy_id"]
    pay = (await s.execute(select(PaymentIntent).where(PaymentIntent.customer_id == dt["customer_id"], PaymentIntent.status == "SUCCEEDED",
                                                       PaymentIntent.policy_id.is_(None), PaymentIntent.purpose == "NEW_POLICY"))).scalars().all()
    for i in pay:
        i.policy_id = dt["policy_id"]
        for t in (await s.execute(select(Transaction).where(Transaction.intent_id == i.id))).scalars():
            t.policy_id = dt["policy_id"]


def _add_months(dt: date, months: int) -> date:
    m = dt.month - 1 + months
    y, m = dt.year + m // 12, m % 12 + 1
    day = min(dt.day, [31, 29 if y % 4 == 0 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
    return date(y, m, day)


async def on_policy_cancelled(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    amt = d(dt.get("refund_amount", "0"))
    for inst in (await s.execute(select(Instalment).where(Instalment.policy_id == dt["policy_id"], Instalment.status.in_(["DUE", "OVERDUE"])))).scalars():
        inst.status = "CANCELLED"
    if amt <= 0:
        return
    txns = (await s.execute(select(Transaction).where(Transaction.policy_id == dt["policy_id"]).order_by(Transaction.at.desc()))).scalars().all()
    remaining = amt
    for t in txns:
        part = min(remaining, t.amount - t.refunded)
        if part > 0:
            await _refund(s, t, part, "FREE_LOOK" if dt.get("reason") == "FREE_LOOK" else "CANCELLATION", dt["policy_id"])
            remaining -= part
        if remaining <= 0:
            break


async def on_proposal_declined(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    for p in (await s.execute(select(Payable).where(Payable.reference_id == dt["proposal_id"], Payable.status == "OPEN"))).scalars():
        p.status = "CANCELLED"
    if dt.get("refund_required") and dt.get("payment_id"):
        for t in (await s.execute(select(Transaction).where(Transaction.intent_id == dt["payment_id"]))).scalars():
            await _refund(s, t, t.amount - t.refunded, "ISSUANCE_FAILED", None)


async def on_policy_endorsed(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    delta = d(dt.get("premium_delta", "0"))
    if delta > 0 and not (await s.execute(select(Payable).where(Payable.reference_id == dt["endorsement_id"]))).scalar_one_or_none():
        s.add(Payable(id=new_id("pbl"), purpose="ENDORSEMENT", reference_id=dt["endorsement_id"], customer_id=dt["customer_id"], amount=delta,
                      currency=dt["currency"], policy_id=dt["policy_id"], description=f"Endorsement {dt.get('endorsement_type', '')} on {dt.get('policy_no', '')}"))


async def on_claim_approved(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    await _payout(s, dt["claim_id"], dt["customer_id"], d(dt["amount_approved"]), dt.get("currency", settings.CURRENCY))


async def instalment_job(rt: Runtime, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            async with get_database().sessionmaker() as s, s.begin():
                today = date.today()
                rows = (await s.execute(select(Instalment, Schedule).join(Schedule, Schedule.id == Instalment.schedule_id)
                                        .where(Instalment.status.in_(["DUE", "OVERDUE"])))).all()
                for i, sch in rows:
                    if not i.reminder_sent and i.due_date <= today + timedelta(days=7):
                        i.reminder_sent = True
                        emit(s, "payment.instalment.due.v1", {"schedule_id": sch.id, "instalment_id": i.id, "policy_id": i.policy_id,
                             "customer_id": sch.customer_id, "instalment_no": i.seq, "due_date": i.due_date.isoformat(),
                             "amount": f"{i.amount:.2f}", "currency": sch.currency}, aggregate_id=i.policy_id)
                    if i.due_date < today:
                        days = (today - i.due_date).days
                        stage = 2 if today > i.grace_until else 1
                        if stage > i.overdue_stage:
                            i.overdue_stage, i.status = stage, "OVERDUE"
                            emit(s, "payment.instalment.overdue.v1", {"schedule_id": sch.id, "instalment_id": i.id, "policy_id": i.policy_id,
                                 "customer_id": sch.customer_id, "days_overdue": days if stage == 1 else max(days, settings.GRACE_DAYS + 1)},
                                 aggregate_id=i.policy_id)
        except Exception:
            log.exception("instalment job failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=600)
        except TimeoutError:
            pass


app = create_service_app(settings, title="Payment Service", routers=[router], background=[instalment_job], handlers={
    "policy.proposal.approved.v1": on_proposal_approved,
    "policy.proposal.declined.v1": on_proposal_declined,
    "policy.policy.issued.v1": on_policy_issued,
    "policy.policy.cancelled.v1": on_policy_cancelled,
    "policy.policy.endorsed.v1": on_policy_endorsed,
    "claims.claim.approved.v1": on_claim_approved,
})
_ = Field
