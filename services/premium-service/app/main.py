"""premium-service: versioned rulesets (maker-checker) + deterministic rating engine."""
from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from insurasafe_common.app import Runtime, create_service_app
from insurasafe_common.catalog import PRODUCTS
from insurasafe_common.db import Base, JSONType, TimestampMixin, get_database, get_session
from insurasafe_common.errors import ApiError, conflict, not_found
from insurasafe_common.events import emit
from insurasafe_common.ids import d, new_id
from insurasafe_common.security import CurrentUser, require_roles
from insurasafe_common.settings import ServiceSettings
from insurasafe_common.web import check_if_match, decode_cursor, etag, page
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Date, String, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from .rating import RatingError, calculate, validate_definition
from .risk import DEFAULT_RISK_RULES, score as risk_score_fn, validate as validate_risk


class Settings(ServiceSettings):
    APP_NAME: str = "premium-service"
    PORT: int = 8005
    DATABASE_URL: str = "postgresql+asyncpg://insurasafe:insurasafe@localhost:5432/premium_db"


settings = Settings()


class Ruleset(TimestampMixin, Base):
    __tablename__ = "rulesets"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    product_code: Mapped[str] = mapped_column(String(20), index=True)
    ruleset_version: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="DRAFT")  # DRAFT PENDING_APPROVAL PUBLISHED RETIRED
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    definition: Mapped[dict[str, Any]] = mapped_column(JSONType)
    checksum: Mapped[str] = mapped_column(String(64))
    maker_id: Mapped[str] = mapped_column(String(40), default="system")
    checker_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    comment: Mapped[str | None] = mapped_column(String(500), nullable=True)


def checksum(defn: dict) -> str:
    return hashlib.sha256(json.dumps(defn, sort_keys=True).encode()).hexdigest()


def out(r: Ruleset) -> dict:
    return {"id": r.id, "product_code": r.product_code, "version": r.ruleset_version, "status": r.status,
            "effective_from": r.effective_from, "effective_to": r.effective_to, "definition": r.definition,
            "checksum": r.checksum, "maker_id": r.maker_id, "checker_id": r.checker_id, "updated_at": r.updated_at}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CalculateRequest(Strict):
    product_code: str
    as_of: date | None = None
    sum_insured: str | int | float
    term_years: int = Field(default=1, ge=1, le=40)
    payment_plan: str = "ANNUAL"
    riders: list[str] = []
    channel: str = "WEB"
    risk_details: dict[str, Any]
    ruleset_id: str | None = None
    purpose: Literal["QUOTE", "RENEWAL", "ENDORSEMENT", "SIMULATION", "ESTIMATE"] = "ESTIMATE"
    reference_id: str | None = None


class RulesetIn(Strict):
    product_code: str
    version: str = Field(min_length=1, max_length=20)
    effective_from: date
    effective_to: date | None = None
    definition: dict[str, Any]


class SimulateRequest(Strict):
    ruleset_id: str
    cases: list[CalculateRequest] = Field(max_length=500)


class PublishRequest(Strict):
    comment: str | None = None


router = APIRouter(tags=["Premium"])
Session = Annotated[AsyncSession, Depends(get_session)]


async def active_ruleset(s: AsyncSession, product: str, as_of: date) -> Ruleset:
    r = (await s.execute(select(Ruleset).where(
        Ruleset.product_code == product, Ruleset.status == "PUBLISHED", Ruleset.effective_from <= as_of,
        or_(Ruleset.effective_to.is_(None), Ruleset.effective_to >= as_of)).order_by(Ruleset.effective_from.desc()))).scalars().first()
    if r is None:
        raise ApiError(404, "RULESET_NOT_FOUND", "No published premium rules for this product", product)
    return r


def _rate(r: Ruleset, body: CalculateRequest) -> dict:
    inputs = body.model_dump(exclude={"product_code", "as_of", "ruleset_id"})
    inputs["sum_insured"] = str(body.sum_insured)
    try:
        return calculate(r.definition, inputs, ruleset_id=r.id, ruleset_version=r.ruleset_version, currency=settings.CURRENCY)
    except RatingError as e:
        raise ApiError(422, e.code, "Cannot rate this risk", str(e), [{"field": e.field, "message": str(e), "code": e.code}] if e.field else []) from e


@router.post("/v1/premium/calculate")
async def calc(body: CalculateRequest, s: Session, user: CurrentUser = Depends(require_roles("ANY"))) -> dict:
    if body.ruleset_id:
        r = await s.get(Ruleset, body.ruleset_id)
        if not r or r.product_code != body.product_code:
            raise not_found("ruleset")
    else:
        r = await active_ruleset(s, body.product_code, body.as_of or date.today())
    res = _rate(r, body)
    if body.purpose in ("QUOTE", "RENEWAL", "ENDORSEMENT"):  # PremiumCalculated event (analytics / audit)
        emit(s, "premium.premium.calculated.v1", {"product_code": body.product_code, "purpose": body.purpose, "reference_id": body.reference_id,
             "ruleset_id": r.id, "ruleset_version": r.ruleset_version, "total_premium": res["total_premium"], "currency": res["currency"]},
             aggregate_id=body.reference_id or r.id, actor_id=user.sub)
        await s.commit()
    return res


@router.post("/v1/premium/simulate")
async def simulate(body: SimulateRequest, s: Session, _: CurrentUser = Depends(require_roles("PRICING_ANALYST", "ACTUARY"))) -> dict:
    r = await s.get(Ruleset, body.ruleset_id)
    if not r:
        raise not_found("ruleset")
    results, deltas = [], []
    for i, case in enumerate(body.cases):
        res = _rate(r, case)
        results.append(res)
        try:
            pub = _rate(await active_ruleset(s, r.product_code, date.today()), case)
            deltas.append({"case": i, "delta_pct": float((d(res["total_premium"]) / d(pub["total_premium"]) - 1) * 100)})
        except ApiError:
            pass
    return {"results": results, "vs_published": deltas}


ADMIN_READ = require_roles("PRICING_ANALYST", "ACTUARY", "ADMIN")


@router.get("/v1/admin/rulesets")
async def list_rulesets(s: Session, product_code: str | None = None, status: str | None = None, limit: int = Query(50, ge=1, le=100),
                        cursor: str | None = None, _: CurrentUser = Depends(ADMIN_READ)) -> dict:
    off = decode_cursor(cursor)
    stmt = select(Ruleset).order_by(Ruleset.product_code, Ruleset.effective_from.desc())
    if product_code:
        stmt = stmt.where(Ruleset.product_code == product_code)
    if status:
        stmt = stmt.where(Ruleset.status == status)
    rows = (await s.execute(stmt.offset(off).limit(limit + 1))).scalars().all()
    return page([out(r) for r in rows[:limit]], off, limit, len(rows) > limit)


@router.get("/v1/admin/rulesets/{ruleset_id}")
async def get_ruleset(ruleset_id: str, response: Response, s: Session, _: CurrentUser = Depends(ADMIN_READ)) -> dict:
    r = await s.get(Ruleset, ruleset_id)
    if not r:
        raise not_found("ruleset")
    response.headers["ETag"] = etag(r.version)
    return out(r)


def _check_defn(defn: dict) -> None:
    errs = validate_definition(defn)
    if errs:
        raise ApiError(422, "RULESET_INVALID", "Ruleset definition is invalid", "; ".join(errs),
                       [{"field": "definition", "message": e, "code": "RULESET_INVALID"} for e in errs])


@router.post("/v1/admin/rulesets", status_code=201)
async def create_ruleset(body: RulesetIn, s: Session, user: CurrentUser = Depends(require_roles("PRICING_ANALYST"))) -> dict:
    _check_defn(body.definition)
    r = Ruleset(id=new_id("rls"), product_code=body.product_code, ruleset_version=body.version, status="DRAFT",
                effective_from=body.effective_from, effective_to=body.effective_to, definition=body.definition,
                checksum=checksum(body.definition), maker_id=user.sub)
    s.add(r)
    emit(s, "premium.ruleset.drafted.v1", {"ruleset_id": r.id, "product_code": r.product_code, "maker_id": user.sub}, aggregate_id=r.id, actor_id=user.sub)
    await s.commit()
    return out(r)


@router.put("/v1/admin/rulesets/{ruleset_id}")
async def update_ruleset(ruleset_id: str, body: RulesetIn, request: Request, response: Response, s: Session,
                         user: CurrentUser = Depends(require_roles("PRICING_ANALYST"))) -> dict:
    r = await s.get(Ruleset, ruleset_id)
    if not r:
        raise not_found("ruleset")
    check_if_match(request, r.version)
    if r.status != "DRAFT":
        raise conflict("STATE_CONFLICT", "Only DRAFT rulesets can be edited")
    _check_defn(body.definition)
    r.ruleset_version, r.effective_from, r.effective_to, r.definition = body.version, body.effective_from, body.effective_to, body.definition
    r.checksum, r.version = checksum(body.definition), r.version + 1
    await s.commit()
    response.headers["ETag"] = etag(r.version)
    return out(r)


@router.post("/v1/admin/rulesets/{ruleset_id}/submit")
async def submit(ruleset_id: str, s: Session, user: CurrentUser = Depends(require_roles("PRICING_ANALYST"))) -> dict:
    r = await s.get(Ruleset, ruleset_id)
    if not r:
        raise not_found("ruleset")
    if r.status != "DRAFT":
        raise conflict("STATE_CONFLICT", "Only DRAFT rulesets can be submitted")
    r.status = "PENDING_APPROVAL"
    await s.commit()
    return out(r)


@router.post("/v1/admin/rulesets/{ruleset_id}/publish")
async def publish(ruleset_id: str, body: PublishRequest, s: Session, user: CurrentUser = Depends(require_roles("ACTUARY"))) -> dict:
    r = await s.get(Ruleset, ruleset_id, with_for_update=True)
    if not r:
        raise not_found("ruleset")
    if r.status != "PENDING_APPROVAL":
        raise conflict("STATE_CONFLICT", "Ruleset must be PENDING_APPROVAL")
    if r.maker_id == user.sub:
        raise conflict("MAKER_CHECKER_REQUIRED", "The maker cannot approve their own ruleset")
    # close the currently open published ruleset; reject true overlaps (PR-05)
    others = (await s.execute(select(Ruleset).where(Ruleset.product_code == r.product_code, Ruleset.status == "PUBLISHED", Ruleset.id != r.id))).scalars().all()
    for o in others:
        if o.effective_from >= r.effective_from:
            raise conflict("RULESET_OVERLAP", f"Published ruleset {o.id} starts on/after {r.effective_from}")
        if o.effective_to is None or o.effective_to >= r.effective_from:
            o.effective_to = date.fromordinal(r.effective_from.toordinal() - 1)
    r.status, r.checker_id, r.comment = "PUBLISHED", user.sub, body.comment
    emit(s, "premium.ruleset.published.v1", {"ruleset_id": r.id, "product_code": r.product_code, "effective_from": r.effective_from.isoformat()},
         aggregate_id=r.id, actor_id=user.sub)
    await s.commit()
    return out(r)


def _diff(a: Any, b: Any, path: str = "") -> list[dict]:
    if isinstance(a, dict) and isinstance(b, dict):
        out_: list[dict] = []
        for k in sorted(set(a) | set(b)):
            out_ += _diff(a.get(k), b.get(k), f"{path}/{k}")
        return out_
    return [] if a == b else [{"path": path or "/", "from": a, "to": b}]


@router.get("/v1/admin/rulesets/{ruleset_id}/diff/{other_id}")
async def diff(ruleset_id: str, other_id: str, s: Session, _: CurrentUser = Depends(require_roles("PRICING_ANALYST", "ACTUARY"))) -> dict:
    a, b = await s.get(Ruleset, ruleset_id), await s.get(Ruleset, other_id)
    if not a or not b:
        raise not_found("ruleset")
    return {"changes": _diff(a.definition, b.definition)}


# ================================================================== risk rules (configurable underwriting scoring)
class RiskRuleset(TimestampMixin, Base):
    __tablename__ = "risk_rulesets"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    ruleset_version: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    definition: Mapped[dict[str, Any]] = mapped_column(JSONType)
    checksum: Mapped[str] = mapped_column(String(64))
    maker_id: Mapped[str] = mapped_column(String(40), default="system")
    checker_id: Mapped[str | None] = mapped_column(String(40), nullable=True)


def risk_out(r: RiskRuleset) -> dict:
    return {"id": r.id, "name": r.name, "version": r.ruleset_version, "status": r.status, "effective_from": r.effective_from,
            "effective_to": r.effective_to, "definition": r.definition, "checksum": r.checksum, "maker_id": r.maker_id,
            "checker_id": r.checker_id, "updated_at": r.updated_at}


class RiskScoreRequest(Strict):
    product_code: str
    line: str
    sum_insured: str | int | float
    risk_details: dict[str, Any] = {}
    declarations: dict[str, Any] = {}
    duplicate_active: bool = False
    sanctions_hit: bool = False


class RiskRulesetIn(Strict):
    name: str = Field(default="Underwriting risk rules", max_length=80)
    version: str = Field(min_length=1, max_length=20)
    effective_from: date
    definition: dict[str, Any]


async def active_risk(s: AsyncSession, as_of: date) -> RiskRuleset:
    r = (await s.execute(select(RiskRuleset).where(RiskRuleset.status == "PUBLISHED", RiskRuleset.effective_from <= as_of,
                                                   or_(RiskRuleset.effective_to.is_(None), RiskRuleset.effective_to >= as_of))
                         .order_by(RiskRuleset.effective_from.desc()))).scalars().first()
    if r is None:
        raise ApiError(404, "RISK_RULES_NOT_FOUND", "No published risk rules")
    return r


@router.post("/v1/risk/score", tags=["Risk"])
async def risk_score(body: RiskScoreRequest, s: Session, user: CurrentUser = Depends(require_roles("ANY"))) -> dict:
    r = await active_risk(s, date.today())
    ctx = {**body.risk_details, "line": body.line, "product_code": body.product_code, "sum_insured": str(body.sum_insured),
           "declarations": body.declarations, "duplicate_active": body.duplicate_active, "sanctions_hit": body.sanctions_hit}
    res = risk_score_fn(r.definition, ctx)
    return {**res, "risk_ruleset_id": r.id, "risk_ruleset_version": r.ruleset_version}


@router.get("/v1/admin/risk-rulesets", tags=["Risk"])
async def list_risk(s: Session, _: CurrentUser = Depends(require_roles("UNDERWRITER", "ACTUARY", "PRICING_ANALYST", "ADMIN"))) -> dict:
    rows = (await s.execute(select(RiskRuleset).order_by(RiskRuleset.effective_from.desc(), RiskRuleset.created_at.desc()))).scalars()
    return {"items": [risk_out(r) for r in rows], "next_cursor": None}


@router.get("/v1/admin/risk-rulesets/{ruleset_id}", tags=["Risk"])
async def get_risk(ruleset_id: str, response: Response, s: Session, _: CurrentUser = Depends(require_roles("UNDERWRITER", "ACTUARY", "PRICING_ANALYST", "ADMIN"))) -> dict:
    r = await s.get(RiskRuleset, ruleset_id)
    if not r:
        raise not_found("risk_ruleset")
    response.headers["ETag"] = etag(r.version)
    return risk_out(r)


def _check_risk(defn: dict) -> None:
    errs = validate_risk(defn)
    if errs:
        raise ApiError(422, "RISK_RULES_INVALID", "Risk ruleset is invalid", "; ".join(errs), [{"field": "definition", "message": e, "code": "INVALID"} for e in errs])


@router.post("/v1/admin/risk-rulesets", status_code=201, tags=["Risk"])
async def create_risk(body: RiskRulesetIn, s: Session, user: CurrentUser = Depends(require_roles("UNDERWRITER", "PRICING_ANALYST"))) -> dict:
    _check_risk(body.definition)
    r = RiskRuleset(id=new_id("rrs"), name=body.name, ruleset_version=body.version, effective_from=body.effective_from,
                    definition=body.definition, checksum=checksum(body.definition), maker_id=user.sub, status="DRAFT")
    s.add(r)
    await s.commit()
    return risk_out(r)


@router.put("/v1/admin/risk-rulesets/{ruleset_id}", tags=["Risk"])
async def update_risk(ruleset_id: str, body: RiskRulesetIn, request: Request, response: Response, s: Session,
                      user: CurrentUser = Depends(require_roles("UNDERWRITER", "PRICING_ANALYST"))) -> dict:
    r = await s.get(RiskRuleset, ruleset_id)
    if not r:
        raise not_found("risk_ruleset")
    check_if_match(request, r.version)
    if r.status != "DRAFT":
        raise conflict("STATE_CONFLICT", "Only DRAFT risk rulesets can be edited")
    _check_risk(body.definition)
    r.name, r.ruleset_version, r.effective_from, r.definition = body.name, body.version, body.effective_from, body.definition
    r.checksum, r.version = checksum(body.definition), r.version + 1
    await s.commit()
    response.headers["ETag"] = etag(r.version)
    return risk_out(r)


@router.post("/v1/admin/risk-rulesets/{ruleset_id}/submit", tags=["Risk"])
async def submit_risk(ruleset_id: str, s: Session, user: CurrentUser = Depends(require_roles("UNDERWRITER", "PRICING_ANALYST"))) -> dict:
    r = await s.get(RiskRuleset, ruleset_id)
    if not r:
        raise not_found("risk_ruleset")
    if r.status != "DRAFT":
        raise conflict("STATE_CONFLICT", "Only DRAFT risk rulesets can be submitted")
    r.status = "PENDING_APPROVAL"
    emit(s, "premium.risk_ruleset.drafted.v1", {"ruleset_id": r.id, "name": r.name, "maker_id": r.maker_id}, aggregate_id=r.id, actor_id=user.sub)
    await s.commit()
    return risk_out(r)


@router.post("/v1/admin/risk-rulesets/{ruleset_id}/publish", tags=["Risk"])
async def publish_risk(ruleset_id: str, body: PublishRequest, s: Session, user: CurrentUser = Depends(require_roles("ACTUARY"))) -> dict:
    r = await s.get(RiskRuleset, ruleset_id, with_for_update=True)
    if not r:
        raise not_found("risk_ruleset")
    if r.status != "PENDING_APPROVAL":
        raise conflict("STATE_CONFLICT", "Risk ruleset must be PENDING_APPROVAL")
    if r.maker_id == user.sub:
        raise conflict("MAKER_CHECKER_REQUIRED", "The maker cannot approve their own risk rules")
    for o in (await s.execute(select(RiskRuleset).where(RiskRuleset.status == "PUBLISHED", RiskRuleset.id != r.id))).scalars():
        if o.effective_from >= r.effective_from:
            raise conflict("RULESET_OVERLAP", f"Published risk ruleset {o.id} starts on/after {r.effective_from}")
        if o.effective_to is None or o.effective_to >= r.effective_from:
            o.effective_to = date.fromordinal(r.effective_from.toordinal() - 1)
    r.status, r.checker_id = "PUBLISHED", user.sub
    emit(s, "premium.risk_ruleset.published.v1", {"ruleset_id": r.id, "effective_from": r.effective_from.isoformat()}, aggregate_id=r.id, actor_id=user.sub)
    await s.commit()
    return risk_out(r)


class RiskTestRequest(Strict):
    definition: dict[str, Any]
    cases: list[RiskScoreRequest] = Field(max_length=200)


@router.post("/v1/admin/risk-rulesets/test", tags=["Risk"])
async def test_risk(body: RiskTestRequest, _: CurrentUser = Depends(require_roles("UNDERWRITER", "PRICING_ANALYST", "ACTUARY"))) -> dict:
    _check_risk(body.definition)
    return {"results": [risk_score_fn(body.definition, {**c.risk_details, "line": c.line, "product_code": c.product_code, "sum_insured": str(c.sum_insured),
                                                        "declarations": c.declarations, "duplicate_active": c.duplicate_active, "sanctions_hit": c.sanctions_hit})
                        for c in body.cases]}


async def seed(rt: Runtime) -> None:
    async with get_database().sessionmaker() as s:
        existing = set((await s.execute(select(Ruleset.product_code))).scalars().all())
        for p in PRODUCTS:
            if p["code"] not in existing:
                s.add(Ruleset(id=new_id("rls"), product_code=p["code"], ruleset_version="2026.1", status="PUBLISHED",
                              effective_from=date(2026, 1, 1), definition=p["rating"], checksum=checksum(p["rating"]),
                              maker_id="seed", checker_id="seed"))
        if (await s.execute(select(RiskRuleset.id))).first() is None:
            s.add(RiskRuleset(id=new_id("rrs"), name="Underwriting risk rules", ruleset_version="2026.1", status="PUBLISHED", effective_from=date(2026, 1, 1),
                              definition=DEFAULT_RISK_RULES, checksum=checksum(DEFAULT_RISK_RULES), maker_id="seed", checker_id="seed"))
        await s.commit()


app = create_service_app(settings, title="Premium Service", routers=[router], startup=[seed])
