"""quote-service: risk capture (validated against product risk_schema), premium via premium-service, immutable versions."""
from __future__ import annotations

import hashlib
import json
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal

import jsonschema
from fastapi import APIRouter, Depends, Query, Request
from insurasafe_common.app import create_service_app
from insurasafe_common.db import Base, JSONType, TimestampMixin, get_session
from insurasafe_common.errors import ApiError, conflict, not_found, unprocessable
from insurasafe_common.events import emit
from insurasafe_common.ids import d, new_id
from insurasafe_common.security import CurrentUser, require_roles
from insurasafe_common.settings import ServiceSettings
from insurasafe_common.web import ServiceClient, decode_cursor, idempotent, page
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Date, ForeignKey, Integer, Numeric, String, UniqueConstraint, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column, relationship


class Settings(ServiceSettings):
    APP_NAME: str = "quote-service"
    PORT: int = 8004
    DATABASE_URL: str = "postgresql+asyncpg://insurasafe:insurasafe@localhost:5432/quote_db"
    QUOTE_VALIDITY_DAYS: int = 30


settings = Settings()
premium = ServiceClient(settings.PREMIUM_URL, timeout=2.0, retries=1)
policy = ServiceClient(settings.POLICY_URL, timeout=3.0)


class QuoteVersion(Base):
    __tablename__ = "quote_versions"
    __table_args__ = (UniqueConstraint("quote_id", "version"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    quote_id: Mapped[str] = mapped_column(ForeignKey("quotes.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    sum_insured: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    term_years: Mapped[int] = mapped_column(Integer, default=1)
    payment_plan: Mapped[str] = mapped_column(String(12), default="ANNUAL")
    riders: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    risk_details: Mapped[dict[str, Any]] = mapped_column(JSONType)
    premium: Mapped[dict[str, Any]] = mapped_column(JSONType)
    total_premium: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    ruleset_id: Mapped[str] = mapped_column(String(40))


class Quote(TimestampMixin, Base):
    __tablename__ = "quotes"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(String(40), index=True)
    customer_email: Mapped[str] = mapped_column(String(254), default="")
    product_code: Mapped[str] = mapped_column(String(20))
    product_name: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(12), default="QUOTED")
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    valid_until: Mapped[date] = mapped_column(Date)
    channel: Mapped[str] = mapped_column(String(12), default="WEB")
    renewal_of: Mapped[str | None] = mapped_column(String(40), nullable=True)
    versions: Mapped[list[QuoteVersion]] = relationship(lazy="selectin", order_by=QuoteVersion.version, cascade="all, delete-orphan")

    @property
    def current(self) -> QuoteVersion:
        return next(v for v in self.versions if v.version == self.current_version)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QuoteRequest(Strict):
    product_code: str = Field(min_length=3, max_length=20)
    sum_insured: str | int | float
    term_years: int = Field(default=1, ge=1, le=40)
    payment_plan: Literal["ANNUAL", "HALF_YEARLY", "QUARTERLY", "MONTHLY"] = "ANNUAL"
    riders: list[str] = []
    risk_details: dict[str, Any]
    channel: Literal["WEB", "MOBILE", "AGENT", "ASSISTANT"] = "WEB"
    renewal_of: str | None = None


class RecalcRequest(Strict):
    sum_insured: str | int | float | None = None
    term_years: int | None = Field(default=None, ge=1, le=40)
    payment_plan: Literal["ANNUAL", "HALF_YEARLY", "QUARTERLY", "MONTHLY"] | None = None
    riders: list[str] | None = None
    risk_details: dict[str, Any] | None = None


class CompareRequest(Strict):
    quote_ids: list[str] = Field(min_length=2, max_length=4)


_products: dict[str, tuple[float, dict]] = {}


async def product(code: str) -> dict:
    hit = _products.get(code)
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    p = await policy.get(f"/v1/products/{code}")
    _products[code] = (time.time(), p)
    return p


def validate_risk(p: dict, si: Decimal, rd: dict, riders: list[str]) -> None:
    errors = [{"field": "risk_details." + ".".join(str(x) for x in e.absolute_path) if e.absolute_path else "risk_details",
               "message": e.message, "code": e.validator.upper()} for e in jsonschema.Draft202012Validator(p["risk_schema"]).iter_errors(rd)]
    rng = p["sum_insured_range"]
    if not d(rng["min"]) <= si <= d(rng["max"]):
        errors.append({"field": "sum_insured", "message": f"must be between {rng['min']} and {rng['max']}", "code": "RANGE"})
    bad = sorted(set(riders) - set(p["riders"]))
    if bad:
        errors.append({"field": "riders", "message": f"not available: {', '.join(bad)}", "code": "ENUM"})
    if errors:
        raise ApiError(422, "QUOTE_PRODUCT_INELIGIBLE" if any(e["code"] in ("MINIMUM", "MAXIMUM", "RANGE") for e in errors) else "VALIDATION_FAILED",
                       "Risk details are not valid for this product", errors[0]["message"], errors)


async def rate(r: Any, token: str, code: str, si: Decimal, term: int, plan: str, riders: list[str], rd: dict, channel: str) -> dict:
    body = {"product_code": code, "sum_insured": f"{si}", "term_years": term, "payment_plan": plan, "riders": riders, "risk_details": rd, "channel": channel,
            "purpose": "QUOTE"}
    key = "qcache:" + hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
    cached = await r.get(key)
    if cached:
        return json.loads(cached)
    res = await premium.post("/v1/premium/calculate", token, json=body)
    await r.set(key, json.dumps(res), ex=600)
    return res


def out(q: Quote) -> dict:
    v = q.current
    return {"id": q.id, "customer_id": q.customer_id, "product_code": q.product_code, "product_name": q.product_name, "status": q.status,
            "version": q.current_version, "valid_until": q.valid_until, "sum_insured": f"{v.sum_insured:.2f}", "term_years": v.term_years,
            "payment_plan": v.payment_plan, "riders": v.riders, "risk_details": v.risk_details, "premium": v.premium,
            "renewal_of": q.renewal_of, "created_at": q.created_at}


def quote_event(q: Quote) -> dict:
    v = q.current
    return {"quote_id": q.id, "version": q.current_version, "customer_id": q.customer_id, "customer_email": q.customer_email,
            "product_code": q.product_code, "product_name": q.product_name, "sum_insured": f"{v.sum_insured:.2f}", "term_years": v.term_years,
            "payment_plan": v.payment_plan, "riders": v.riders, "risk_details": v.risk_details, "premium": v.premium,
            "total_premium": v.premium["total_premium"], "currency": v.premium["currency"], "valid_until": q.valid_until.isoformat()}


router = APIRouter(tags=["Quotes"])
Session = Annotated[AsyncSession, Depends(get_session)]


async def _get(s: AsyncSession, quote_id: str, user: CurrentUser) -> Quote:
    q = await s.get(Quote, quote_id)
    if not q or (not user.is_staff and q.customer_id != user.sub):
        raise not_found("quote")
    if q.status == "QUOTED" and q.valid_until < date.today():
        q.status = "EXPIRED"
        emit(s, "quote.quote.expired.v1", {"quote_id": q.id, "customer_id": q.customer_id}, aggregate_id=q.id)
        await s.commit()
    return q


@router.post("/v1/quotes", status_code=201)
async def create(body: QuoteRequest, request: Request, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER", "AGENT"))) -> dict:
    p = await product(body.product_code)
    si = d(body.sum_insured)
    validate_risk(p, si, body.risk_details, body.riders)
    prem = await rate(request.app.state.rt.redis, user.token, p["code"], si, body.term_years, body.payment_plan, body.riders, body.risk_details, body.channel)
    q = Quote(id=new_id("quo"), customer_id=user.sub, customer_email=user.email, product_code=p["code"], product_name=p["name"], status="QUOTED",
              current_version=1, valid_until=date.today() + timedelta(days=settings.QUOTE_VALIDITY_DAYS), channel=body.channel, renewal_of=body.renewal_of,
              versions=[QuoteVersion(id=new_id("qv"), version=1, sum_insured=si, term_years=body.term_years, payment_plan=body.payment_plan,
                                     riders=body.riders, risk_details=body.risk_details, premium=prem, total_premium=d(prem["total_premium"]),
                                     ruleset_id=prem["ruleset_id"])])
    s.add(q)
    emit(s, "quote.quote.created.v1", quote_event(q), aggregate_id=q.id, actor_id=user.sub)
    await s.commit()
    return out(q)


@router.get("/v1/quotes")
async def list_quotes(s: Session, status: str | None = None, limit: int = Query(20, ge=1, le=100), cursor: str | None = None,
                      user: CurrentUser = Depends(require_roles("CUSTOMER", "AGENT"))) -> dict:
    off = decode_cursor(cursor)
    stmt = select(Quote).where(Quote.customer_id == user.sub).order_by(Quote.created_at.desc())
    if status:
        stmt = stmt.where(Quote.status == status)
    rows = (await s.execute(stmt.offset(off).limit(limit + 1))).scalars().all()
    return page([out(q) for q in rows[:limit]], off, limit, len(rows) > limit)


@router.get("/v1/quotes/{quote_id}")
async def get_quote(quote_id: str, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER", "AGENT", "UNDERWRITER", "SUPPORT", "ADMIN"))) -> dict:
    return out(await _get(s, quote_id, user))


@router.post("/v1/quotes/{quote_id}/recalculate")
async def recalc(quote_id: str, body: RecalcRequest, request: Request, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER", "AGENT"))) -> dict:
    q = await _get(s, quote_id, user)
    if q.status not in ("QUOTED", "EXPIRED"):
        raise conflict("STATE_CONFLICT", f"Quote is {q.status}")
    cur = q.current
    si = d(body.sum_insured) if body.sum_insured is not None else cur.sum_insured
    term = body.term_years or cur.term_years
    plan = body.payment_plan or cur.payment_plan
    riders = body.riders if body.riders is not None else cur.riders
    rd = body.risk_details if body.risk_details is not None else cur.risk_details
    p = await product(q.product_code)
    validate_risk(p, si, rd, riders)
    prem = await rate(request.app.state.rt.redis, user.token, q.product_code, si, term, plan, riders, rd, q.channel)
    q.current_version += 1
    q.versions.append(QuoteVersion(id=new_id("qv"), quote_id=q.id, version=q.current_version, sum_insured=si, term_years=term, payment_plan=plan,
                                   riders=riders, risk_details=rd, premium=prem, total_premium=d(prem["total_premium"]), ruleset_id=prem["ruleset_id"]))
    q.status, q.valid_until = "QUOTED", date.today() + timedelta(days=settings.QUOTE_VALIDITY_DAYS)
    emit(s, "quote.quote.recalculated.v1", quote_event(q), aggregate_id=q.id, actor_id=user.sub)
    await s.commit()
    return out(q)


@router.post("/v1/quotes/{quote_id}/accept")
async def accept(quote_id: str, request: Request, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER"))):
    async def run() -> dict:
        q = await _get(s, quote_id, user)
        if q.status == "EXPIRED":
            raise unprocessable("QUOTE_EXPIRED", "Quote has expired; please recalculate")
        if q.status == "ACCEPTED":
            return out(q)
        if q.status != "QUOTED":
            raise conflict("STATE_CONFLICT", f"Quote is {q.status}")
        q.status = "ACCEPTED"
        emit(s, "quote.quote.accepted.v1", {"quote_id": q.id, "quote_version": q.current_version, "customer_id": q.customer_id}, aggregate_id=q.id, actor_id=user.sub)
        await s.commit()
        return out(q)

    return await idempotent(request, user.sub, 200, run)


@router.post("/v1/quotes/compare")
async def compare(body: CompareRequest, s: Session, user: CurrentUser = Depends(require_roles("CUSTOMER", "AGENT"))) -> dict:
    qs = [await _get(s, i, user) for i in body.quote_ids]
    feats = ["product_name", "sum_insured", "term_years", "payment_plan", "total_premium", "riders"]
    matrix = []
    for f in feats:
        vals = []
        for q in qs:
            o = out(q)
            v = o["premium"]["total_premium"] if f == "total_premium" else o.get(f)
            vals.append(", ".join(v) if isinstance(v, list) else str(v))
        matrix.append({"feature": f, "values": vals})
    return {"quotes": [out(q) for q in qs], "matrix": matrix}


async def on_ruleset_published(s: AsyncSession, e: dict) -> None:
    return None  # cache entries expire in 10 min; quotes keep the ruleset they were priced with (PR-02)


app = create_service_app(settings, title="Quote Service", routers=[router], handlers={"premium.ruleset.published.v1": on_ruleset_published})
_ = datetime
