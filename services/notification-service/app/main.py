"""notification-service: event-driven notifications (in-app + e-mail), versioned Jinja2 templates (sandboxed), preferences."""
from __future__ import annotations

import logging
from datetime import datetime
from email.message import EmailMessage
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from insurasafe_common.app import Runtime, create_service_app
from insurasafe_common.blob import BlobStore
from insurasafe_common.db import Base, JSONType, get_database, get_session
from insurasafe_common.errors import ApiError, not_found
from insurasafe_common.events import emit, short_type
from insurasafe_common.ids import new_id, utcnow
from insurasafe_common.security import CurrentUser, require_roles
from insurasafe_common.settings import ServiceSettings
from insurasafe_common.web import check_if_match, decode_cursor, etag, page
from jinja2.sandbox import SandboxedEnvironment
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Boolean, DateTime, Integer, String, Text, UniqueConstraint, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

log = logging.getLogger("notification-service")


class Settings(ServiceSettings):
    APP_NAME: str = "notification-service"
    PORT: int = 8008
    DATABASE_URL: str = "postgresql+asyncpg://insurasafe:insurasafe@localhost:5432/notification_db"
    SMTP_HOST: str = ""  # Mailpit locally; Azure Communication Services SMTP in Azure
    SMTP_PORT: int = 1025
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_STARTTLS: bool = False
    EMAIL_FROM: str = "InsuraSafe <no-reply@insurasafe.local>"
    PUBLIC_APP_URL: str = "http://localhost:3000"
    ARCHIVE_TO_BLOB: bool = True


settings = Settings()
env = SandboxedEnvironment(autoescape=True)
blob: BlobStore | None = None

# (code, category, subject, body) — seeded as version 1; admins create new versions
TEMPLATES: list[tuple[str, str, str, str]] = [
    ("WELCOME", "TRANSACTIONAL", "Welcome to InsuraSafe", "Hi {{ first_name }}, your InsuraSafe account is ready.{% if verification_url %} Please verify your e-mail: {{ verification_url }}{% endif %}"),
    ("PASSWORD_RESET", "SECURITY", "Reset your InsuraSafe password", "Use this link within 1 hour to set a new password: {{ reset_url }}. If you did not ask for this, ignore this e-mail."),
    ("ACCOUNT_LOCKED", "SECURITY", "Your account was locked", "Your InsuraSafe account was locked ({{ reason }}). If this wasn't you, reset your password or contact support."),
    ("QUOTE_READY", "TRANSACTIONAL", "Your {{ product_name }} quote", "Your quote for {{ product_name }} is {{ currency }} {{ total_premium }} (valid until {{ valid_until }}). The quote PDF is in Documents."),
    ("PROPOSAL_APPROVED", "TRANSACTIONAL", "Your proposal is approved - complete payment", "Good news! Your proposal {{ proposal_id }} is approved. Pay {{ currency }} {{ premium_total }} to issue your policy."),
    ("PROPOSAL_REFERRED", "TRANSACTIONAL", "Your proposal is being reviewed", "Your proposal {{ proposal_id }} needs a quick review by our underwriters. We'll update you within 2 business days."),
    ("PROPOSAL_DECLINED", "TRANSACTIONAL", "Update on your proposal", "We're unable to offer cover for proposal {{ proposal_id }} ({{ reason_code }}). You may request a manual review via support."),
    ("POLICY_ISSUED", "TRANSACTIONAL", "Policy {{ policy_no }} issued", "Your {{ product_name }} policy {{ policy_no }} is active from {{ start_date }} to {{ end_date }}. Your schedule is in Documents."),
    ("RENEWAL_DUE", "REMINDERS", "Renew policy {{ policy_no }}", "Your policy {{ policy_no }} expires on {{ end_date }}. Renew in the app to keep your benefits."),
    ("POLICY_LAPSED", "TRANSACTIONAL", "Policy {{ policy_no }} has lapsed", "We did not receive your premium within the grace period, so policy {{ policy_no }} has lapsed."),
    ("POLICY_CANCELLED", "TRANSACTIONAL", "Policy {{ policy_no }} cancelled", "Policy {{ policy_no }} is cancelled effective {{ effective_date }}. Refund: {{ currency }} {{ refund_amount }}."),
    ("PAYMENT_RECEIVED", "TRANSACTIONAL", "Payment received - {{ receipt_no }}", "We received {{ currency }} {{ amount }}. Receipt {{ receipt_no }} is in Documents."),
    ("PAYMENT_FAILED", "TRANSACTIONAL", "Payment failed", "Your payment {{ payment_id }} failed ({{ failure_code }}). Please try again from the app."),
    ("INSTALMENT_DUE", "REMINDERS", "Premium instalment due {{ due_date }}", "Instalment {{ instalment_no }} of {{ currency }} {{ amount }} is due on {{ due_date }}."),
    ("REFUND_COMPLETED", "TRANSACTIONAL", "Refund processed", "A refund of {{ currency }} {{ amount }} has been processed to your original payment method."),
    ("CLAIM_SUBMITTED", "TRANSACTIONAL", "Claim {{ claim_no }} received", "We've registered claim {{ claim_no }} under policy {{ policy_no }}. Upload the required documents in the app to speed things up."),
    ("CLAIM_ASSIGNED", "TRANSACTIONAL", "Claim {{ claim_no }} assigned", "Claim {{ claim_no }} has been assigned to a claims specialist."),
    ("CLAIM_APPROVED", "TRANSACTIONAL", "Claim {{ claim_no }} approved", "Claim {{ claim_no }} is approved for {{ currency }} {{ amount_approved }}. Payment is on its way."),
    ("CLAIM_REJECTED", "TRANSACTIONAL", "Decision on claim {{ claim_no }}", "We're unable to pay claim {{ claim_no }}. The decision letter in Documents explains why and how to appeal."),
    ("CLAIM_SETTLED", "TRANSACTIONAL", "Claim {{ claim_no }} settled", "{{ currency }} {{ amount }} has been paid for claim {{ claim_no }}."),
    ("CLAIM_WITHDRAWN", "TRANSACTIONAL", "Claim {{ claim_no }} withdrawn", "Claim {{ claim_no }} was withdrawn as requested."),
    ("REPORT_READY", "TRANSACTIONAL", "Your report is ready", "Report {{ report_id }} is ready to download in the admin console."),
]
EVENT_TEMPLATE = {
    "identity.user.registered.v1": "WELCOME", "identity.password.reset_requested.v1": "PASSWORD_RESET", "identity.user.locked.v1": "ACCOUNT_LOCKED",
    "quote.quote.created.v1": "QUOTE_READY", "policy.proposal.approved.v1": "PROPOSAL_APPROVED", "policy.proposal.referred.v1": "PROPOSAL_REFERRED",
    "policy.proposal.declined.v1": "PROPOSAL_DECLINED", "policy.policy.issued.v1": "POLICY_ISSUED", "policy.policy.renewal_due.v1": "RENEWAL_DUE",
    "policy.policy.lapsed.v1": "POLICY_LAPSED", "policy.policy.cancelled.v1": "POLICY_CANCELLED", "payment.payment.succeeded.v1": "PAYMENT_RECEIVED",
    "payment.payment.failed.v1": "PAYMENT_FAILED", "payment.instalment.due.v1": "INSTALMENT_DUE", "payment.refund.completed.v1": "REFUND_COMPLETED",
    "claims.claim.submitted.v1": "CLAIM_SUBMITTED", "claims.claim.assigned.v1": "CLAIM_ASSIGNED", "claims.claim.approved.v1": "CLAIM_APPROVED",
    "claims.claim.rejected.v1": "CLAIM_REJECTED", "claims.claim.settled.v1": "CLAIM_SETTLED", "claims.claim.withdrawn.v1": "CLAIM_WITHDRAWN",
    "analytics.report.generated.v1": "REPORT_READY",
}
LINKS = {"POLICY": "/app/policies/{policy_id}", "CLAIM": "/app/claims/{claim_id}", "QUOTE": "/app/quotes", "PAY": "/app/payments"}


class Contact(Base):
    __tablename__ = "contacts"
    user_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), default="")
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    first_name: Mapped[str] = mapped_column(String(80), default="")


class Template(Base):
    __tablename__ = "templates"
    __table_args__ = (UniqueConstraint("code", "channel", "locale", "version"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    code: Mapped[str] = mapped_column(String(40), index=True)
    category: Mapped[str] = mapped_column(String(16))
    channel: Mapped[str] = mapped_column(String(8), default="EMAIL")
    locale: Mapped[str] = mapped_column(String(8), default="en")
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(10), default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("event_id", "user_id"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(40), index=True)
    event_id: Mapped[str] = mapped_column(String(40))
    template_code: Mapped[str] = mapped_column(String(40))
    template_version: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(200), nullable=True)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Delivery(Base):
    __tablename__ = "deliveries"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    notification_id: Mapped[str] = mapped_column(String(40), index=True)
    channel: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(12))
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Preference(Base):
    __tablename__ = "preferences"
    user_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSONType)


DEFAULT_PREFS = [{"channel": ch, "category": cat, "enabled": True} for ch in ("EMAIL", "IN_APP", "SMS") for cat in ("TRANSACTIONAL", "REMINDERS", "MARKETING")]


async def send_email(to: str, subject: str, body: str) -> None:
    import aiosmtplib

    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.EMAIL_FROM, to, subject
    msg.set_content(body)
    await aiosmtplib.send(msg, hostname=settings.SMTP_HOST, port=settings.SMTP_PORT, username=settings.SMTP_USER or None,
                          password=settings.SMTP_PASSWORD or None, start_tls=settings.SMTP_STARTTLS, timeout=10)


async def active_template(s: AsyncSession, code: str) -> Template | None:
    return (await s.execute(select(Template).where(Template.code == code, Template.status == "ACTIVE").order_by(Template.version.desc()))).scalars().first()


def _enabled(prefs: list[dict], channel: str, category: str) -> bool:
    if category in ("TRANSACTIONAL", "SECURITY"):
        return True  # cannot be disabled
    return next((p["enabled"] for p in prefs if p["channel"] == channel and p["category"] == category), True)


async def notify(s: AsyncSession, e: dict) -> None:
    t = short_type(e)
    code = EVENT_TEMPLATE.get(t)
    dt = e["data"]
    uid = dt.get("customer_id") or dt.get("user_id") or dt.get("requested_by")
    if not code or not uid:
        return
    if t == "identity.user.registered.v1" and dt.get("user_type") == "STAFF" and not dt.get("verification_url"):
        return
    tpl = await active_template(s, code)
    if not tpl:
        return
    contact = await s.get(Contact, uid)
    ctx = {"first_name": contact.first_name if contact else "", **{k: v for k, v in dt.items() if not isinstance(v, (dict, list))}}
    subject, body = env.from_string(tpl.subject).render(**ctx), env.from_string(tpl.body).render(**ctx)
    link = LINKS["POLICY"].format(**dt) if "policy_id" in dt and dt.get("policy_id") else (
        LINKS["CLAIM"].format(**dt) if "claim_id" in dt else LINKS["PAY"] if t.startswith("payment") or code == "PROPOSAL_APPROVED" else None)
    n = Notification(id=new_id("ntf"), user_id=uid, event_id=e["id"], template_code=code, template_version=tpl.version, category=tpl.category,
                     title=subject, body=body, link=link)
    s.add(n)
    pref_row = await s.get(Preference, uid)
    prefs = pref_row.data["items"] if pref_row else DEFAULT_PREFS
    s.add(Delivery(id=new_id("dlv"), notification_id=n.id, channel="IN_APP", status="DELIVERED"))
    email = (contact.email if contact else "") or dt.get("email", "")
    if email and _enabled(prefs, "EMAIL", tpl.category):
        status, err = "SUPPRESSED", "SMTP not configured"
        if settings.SMTP_HOST:
            try:
                await send_email(email, subject, body + f"\n\n{settings.PUBLIC_APP_URL}{link or ''}")
                status, err = "SENT", None
            except Exception as exc:  # retry via redelivery would duplicate in-app; record failure instead
                status, err = "FAILED", str(exc)[:300]
                log.warning("email failed: %s", exc)
        s.add(Delivery(id=new_id("dlv"), notification_id=n.id, channel="EMAIL", status=status, error=err))
        emit(s, f"notification.delivery.{'sent' if status == 'SENT' else 'failed'}.v1", {"notification_id": n.id, "channel": "EMAIL", "error": err or ""},
             aggregate_id=n.id)
        if blob is not None and settings.ARCHIVE_TO_BLOB and status == "SENT":
            try:
                await blob.upload("notifications", f"{settings.TENANT_ID}/{utcnow():%Y/%m}/{n.id}/email.txt",
                                  f"To: {email}\nSubject: {subject}\n\n{body}".encode(), "text/plain", {"notification_id": n.id})
            except Exception:
                log.warning("archive failed for %s", n.id)


async def on_contact(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    uid = dt.get("user_id")
    if not uid:
        return
    c = await s.get(Contact, uid) or Contact(user_id=uid)
    c.email = dt.get("email") or c.email
    c.phone = dt.get("phone_e164") or c.phone
    c.first_name = dt.get("first_name") or c.first_name
    s.add(c)
    await s.flush()


async def on_registered(s: AsyncSession, e: dict) -> None:
    await on_contact(s, e)
    await notify(s, e)


router = APIRouter(tags=["Notifications"])
Session = Annotated[AsyncSession, Depends(get_session)]


def n_out(n: Notification) -> dict:
    return {"id": n.id, "category": n.category, "title": n.title, "body": n.body, "link": n.link, "read": n.read, "created_at": n.created_at}


@router.get("/v1/notifications")
async def inbox(s: Session, unread: bool = False, limit: int = Query(20, ge=1, le=100), cursor: str | None = None, user: CurrentUser = Depends(require_roles("ANY"))) -> dict:
    off = decode_cursor(cursor)
    stmt = select(Notification).where(Notification.user_id == user.sub).order_by(Notification.created_at.desc())
    if unread:
        stmt = stmt.where(Notification.read.is_(False))
    rows = (await s.execute(stmt.offset(off).limit(limit + 1))).scalars().all()
    res = page([n_out(n) for n in rows[:limit]], off, limit, len(rows) > limit)
    res["unread_count"] = (await s.execute(select(func.count()).select_from(Notification).where(Notification.user_id == user.sub, Notification.read.is_(False)))).scalar()
    return res


@router.post("/v1/notifications/{notification_id}/read", status_code=204)
async def mark_read(notification_id: str, s: Session, user: CurrentUser = Depends(require_roles("ANY"))) -> Response:
    n = await s.get(Notification, notification_id)
    if not n or n.user_id != user.sub:
        raise not_found("notification")
    n.read = True
    await s.commit()
    return Response(status_code=204)


class Pref(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: Literal["EMAIL", "SMS", "IN_APP", "PUSH"]
    category: Literal["TRANSACTIONAL", "REMINDERS", "MARKETING"]
    enabled: bool


class Prefs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[Pref]


@router.get("/v1/notifications/preferences")
async def get_prefs(s: Session, user: CurrentUser = Depends(require_roles("ANY"))) -> dict:
    row = await s.get(Preference, user.sub)
    return {"items": row.data["items"] if row else DEFAULT_PREFS}


@router.put("/v1/notifications/preferences")
async def put_prefs(body: Prefs, s: Session, user: CurrentUser = Depends(require_roles("ANY"))) -> dict:
    if any(p.category == "TRANSACTIONAL" and not p.enabled for p in body.items):
        raise ApiError(422, "TRANSACTIONAL_REQUIRED", "Transactional notifications cannot be disabled")
    row = await s.get(Preference, user.sub)
    data = {"items": [p.model_dump() for p in body.items]}
    if row:
        row.data = data
    else:
        s.add(Preference(user_id=user.sub, data=data))
    await s.commit()
    return data


class TemplateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern=r"^[A-Z_]{3,40}$")
    category: Literal["TRANSACTIONAL", "REMINDERS", "MARKETING", "SECURITY"] = "TRANSACTIONAL"
    channel: Literal["EMAIL", "SMS", "IN_APP"] = "EMAIL"
    locale: str = "en"
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)


def t_out(t: Template) -> dict:
    return {"id": t.id, "code": t.code, "category": t.category, "channel": t.channel, "locale": t.locale, "subject": t.subject, "body": t.body,
            "version": t.version, "status": t.status, "created_at": t.created_at}


@router.get("/v1/admin/notification-templates")
async def list_templates(s: Session, _: CurrentUser = Depends(require_roles("ADMIN", "MARKETING"))) -> dict:
    rows = (await s.execute(select(Template).where(Template.status == "ACTIVE").order_by(Template.code))).scalars()
    return {"items": [t_out(t) for t in rows], "next_cursor": None}


def _validate_template(body: TemplateIn) -> None:
    try:
        env.from_string(body.subject)
        env.from_string(body.body)
    except Exception as exc:
        raise ApiError(422, "TEMPLATE_INVALID", "Template syntax error", str(exc)) from exc


@router.post("/v1/admin/notification-templates", status_code=201)
async def create_template(body: TemplateIn, s: Session, _: CurrentUser = Depends(require_roles("ADMIN"))) -> dict:
    _validate_template(body)
    if await active_template(s, body.code):
        raise ApiError(409, "DUPLICATE_RESOURCE", "Template exists; use PUT to create a new version")
    t = Template(id=new_id("tpl"), **body.model_dump(), version=1)
    s.add(t)
    await s.commit()
    return t_out(t)


@router.put("/v1/admin/notification-templates/{template_id}")
async def new_version(template_id: str, body: TemplateIn, request: Request, response: Response, s: Session, _: CurrentUser = Depends(require_roles("ADMIN"))) -> dict:
    cur = await s.get(Template, template_id)
    if not cur:
        raise not_found("template")
    check_if_match(request, cur.version)
    _validate_template(body)
    cur.status = "RETIRED"  # in-flight renders keep the version they loaded (AC-ADM-06)
    t = Template(id=new_id("tpl"), **{**body.model_dump(), "code": cur.code}, version=cur.version + 1)
    s.add(t)
    await s.commit()
    response.headers["ETag"] = etag(t.version)
    return t_out(t)


class TestSend(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template_code: str
    to: str
    sample_data: dict[str, Any] = {}


@router.post("/v1/admin/notifications/test", status_code=202)
async def test_send(body: TestSend, s: Session, _: CurrentUser = Depends(require_roles("ADMIN"))) -> dict:
    tpl = await active_template(s, body.template_code)
    if not tpl:
        raise not_found("template")
    subject, text_ = env.from_string(tpl.subject).render(**body.sample_data), env.from_string(tpl.body).render(**body.sample_data)
    if settings.SMTP_HOST:
        await send_email(body.to, "[TEST] " + subject, text_)
    return {"message": "Test notification sent" if settings.SMTP_HOST else "Rendered (SMTP not configured)", "subject": subject, "body": text_}


@router.get("/v1/admin/notifications/deliveries")
async def deliveries(s: Session, status: str | None = None, limit: int = Query(50, ge=1, le=100), _: CurrentUser = Depends(require_roles("ADMIN", "SUPPORT"))) -> dict:
    stmt = select(Delivery).order_by(Delivery.at.desc()).limit(limit)
    if status:
        stmt = stmt.where(Delivery.status == status)
    rows = (await s.execute(stmt)).scalars()
    return {"items": [{"notification_id": d.notification_id, "channel": d.channel, "status": d.status, "attempts": d.attempts, "error": d.error, "at": d.at} for d in rows],
            "next_cursor": None}


async def startup(rt: Runtime) -> None:
    global blob
    if settings.BLOB_CONNECTION_STRING or settings.STORAGE_ACCOUNT_URL:
        blob = BlobStore(settings.BLOB_CONNECTION_STRING, settings.STORAGE_ACCOUNT_URL)
    async with get_database().sessionmaker() as s:
        for code, cat, subj, body in TEMPLATES:
            if not (await s.execute(select(Template.id).where(Template.code == code))).first():
                s.add(Template(id=new_id("tpl"), code=code, category=cat, subject=subj, body=body, version=1))
        await s.commit()


handlers: dict = {t: notify for t in EVENT_TEMPLATE}
handlers.update({"identity.user.registered.v1": on_registered, "customer.customer.created.v1": on_contact, "customer.customer.updated.v1": on_contact})
app = create_service_app(settings, title="Notification Service", routers=[router], startup=[startup], handlers=handlers)
