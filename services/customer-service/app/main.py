"""customer-service: profile, addresses, nominees, KYC, consents. Owner key = identity user id (token `sub`)."""
from __future__ import annotations

import base64
import os
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, Depends, Query, Request, Response
from insurasafe_common.app import create_service_app
from insurasafe_common.db import Base, TimestampMixin, get_session
from insurasafe_common.errors import ApiError, conflict, not_found
from insurasafe_common.events import emit
from insurasafe_common.ids import new_id, utcnow
from insurasafe_common.security import CurrentUser, require_roles
from insurasafe_common.settings import ServiceSettings
from insurasafe_common.web import check_if_match, decode_cursor, etag, idempotent, page
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, LargeBinary, Numeric, String, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column


class Settings(ServiceSettings):
    APP_NAME: str = "customer-service"
    PORT: int = 8002
    DATABASE_URL: str = "postgresql+asyncpg://insurasafe:insurasafe@localhost:5432/customer_db"
    KYC_AUTO_VERIFY: bool = True  # local/demo: no external KYC provider
    FIELD_ENCRYPTION_KEY: str = ""  # base64 32 bytes; Key Vault key in Azure


settings = Settings()
_KEY = base64.b64decode(settings.FIELD_ENCRYPTION_KEY) if settings.FIELD_ENCRYPTION_KEY else b"insurasafe-local-dev-key-32bytes"


def encrypt(value: str) -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(_KEY).encrypt(nonce, value.encode(), None)


# ------------------------------------------------------------------ models
class Customer(TimestampMixin, Base):
    __tablename__ = "customers"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    first_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80))
    email: Mapped[str] = mapped_column(String(254))
    phone_e164: Mapped[str | None] = mapped_column(String(20), nullable=True)
    dob: Mapped[date | None] = mapped_column(Date, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(12), nullable=True)
    national_id_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    national_id_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    kyc_status: Mapped[str] = mapped_column(String(10), default="NONE")
    preferred_language: Mapped[str] = mapped_column(String(8), default="en")
    erasure_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Address(Base):
    __tablename__ = "addresses"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(20))
    line1: Mapped[str] = mapped_column(String(120))
    line2: Mapped[str | None] = mapped_column(String(120), nullable=True)
    city: Mapped[str] = mapped_column(String(80))
    state: Mapped[str | None] = mapped_column(String(80), nullable=True)
    postal_code: Mapped[str] = mapped_column(String(12))
    country: Mapped[str] = mapped_column(String(2))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)


class Nominee(Base):
    __tablename__ = "nominees"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    relationship: Mapped[str] = mapped_column(String(12))
    dob: Mapped[date | None] = mapped_column(Date, nullable=True)
    share_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2))


class KycRecord(Base):
    __tablename__ = "kyc_records"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    method: Mapped[str] = mapped_column(String(16))
    id_type: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10))
    document_ref: Mapped[str | None] = mapped_column(String(40), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Consent(Base):
    __tablename__ = "consents"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(24))
    granted: Mapped[bool] = mapped_column(Boolean)
    policy_version: Mapped[str] = mapped_column(String(20), default="v1")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# ------------------------------------------------------------------ schemas
class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


Gender = Literal["FEMALE", "MALE", "OTHER", "UNDISCLOSED"]


class CustomerPatch(Strict):
    first_name: str | None = Field(default=None, min_length=1, max_length=80)
    last_name: str | None = Field(default=None, min_length=1, max_length=80)
    dob: date | None = None
    gender: Gender | None = None
    phone_e164: str | None = Field(default=None, pattern=r"^\+[1-9]\d{7,14}$")
    preferred_language: str | None = Field(default=None, max_length=8)


class AddressIn(Strict):
    type: Literal["RESIDENTIAL", "CORRESPONDENCE", "RISK_LOCATION"]
    line1: str = Field(min_length=1, max_length=120)
    line2: str | None = Field(default=None, max_length=120)
    city: str = Field(min_length=1, max_length=80)
    state: str | None = None
    postal_code: str = Field(min_length=3, max_length=12)
    country: str = Field(pattern=r"^[A-Z]{2}$")
    is_primary: bool = False


class NomineeIn(Strict):
    name: str = Field(min_length=1, max_length=120)
    relationship: Literal["SPOUSE", "CHILD", "PARENT", "SIBLING", "OTHER"]
    dob: date | None = None
    share_pct: Decimal = Field(gt=0, le=100)


class NomineeSet(Strict):
    nominees: list[NomineeIn] = Field(min_length=1, max_length=5)


class KycIn(Strict):
    method: Literal["DOCUMENT", "DIGILOCKER", "VIDEO", "CKYC"]
    id_type: str = Field(min_length=2, max_length=20)
    id_number: str | None = Field(default=None, min_length=4, max_length=40)
    document_id: str | None = None


class ConsentIn(Strict):
    purpose: Literal["MARKETING_EMAIL", "MARKETING_SMS", "DATA_PROCESSING", "AI_ASSISTANT"]
    granted: bool
    policy_version: str = "v1"


class ConsentList(Strict):
    items: list[ConsentIn]


class ErasureIn(Strict):
    confirm: Literal[True]
    reason: str | None = None


def out(c: Customer) -> dict:
    return {"id": c.id, "user_id": c.user_id, "first_name": c.first_name, "last_name": c.last_name, "email": c.email,
            "phone_e164": c.phone_e164, "dob": c.dob, "gender": c.gender, "national_id_last4": c.national_id_last4,
            "kyc_status": c.kyc_status, "preferred_language": c.preferred_language, "version": c.version, "updated_at": c.updated_at}


def addr_out(a: Address) -> dict:
    return {k: getattr(a, k) for k in ("id", "type", "line1", "line2", "city", "state", "postal_code", "country", "is_primary")}


# ------------------------------------------------------------------ routes
router = APIRouter(tags=["Customers"])
Session = Annotated[AsyncSession, Depends(get_session)]
Cust = require_roles("CUSTOMER")


async def _mine(s: AsyncSession, user: CurrentUser) -> Customer:
    c = (await s.execute(select(Customer).where(Customer.user_id == user.sub))).scalar_one_or_none()
    if c is None:  # profile not yet projected from identity event -> create shell
        c = Customer(id=new_id("cus"), user_id=user.sub, first_name="", last_name="", email=user.email)
        s.add(c)
        await s.flush()
    return c


@router.get("/v1/customers/me")
async def get_me(response: Response, s: Session, user: CurrentUser = Depends(Cust)) -> dict:
    c = await _mine(s, user)
    await s.commit()
    response.headers["ETag"] = etag(c.version)
    return out(c)


@router.patch("/v1/customers/me")
async def patch_me(body: CustomerPatch, request: Request, response: Response, s: Session, user: CurrentUser = Depends(Cust)) -> dict:
    c = await _mine(s, user)
    check_if_match(request, c.version)
    changes = body.model_dump(exclude_unset=True)
    if "dob" in changes and changes["dob"] and (date.today() - changes["dob"]).days < 18 * 365:
        raise ApiError(422, "VALIDATION_FAILED", "Policyholder must be at least 18", errors=[{"field": "dob", "message": "min age 18", "code": "MIN"}])
    for k, v in changes.items():
        setattr(c, k, v)
    c.version += 1
    emit(s, "customer.customer.updated.v1", {"customer_id": c.id, "user_id": c.user_id, "changed_fields": sorted(changes),
         "email": c.email, "phone_e164": c.phone_e164, "first_name": c.first_name, "last_name": c.last_name},
         aggregate_id=c.id, actor_id=user.sub)
    await s.commit()
    response.headers["ETag"] = etag(c.version)
    return out(c)


@router.get("/v1/customers/me/addresses")
async def list_addresses(s: Session, user: CurrentUser = Depends(Cust)) -> list[dict]:
    c = await _mine(s, user)
    rows = (await s.execute(select(Address).where(Address.customer_id == c.id))).scalars().all()
    return [addr_out(a) for a in rows]


@router.post("/v1/customers/me/addresses", status_code=201)
async def add_address(body: AddressIn, s: Session, user: CurrentUser = Depends(Cust)) -> dict:
    c = await _mine(s, user)
    if body.is_primary:
        for a in (await s.execute(select(Address).where(Address.customer_id == c.id, Address.type == body.type))).scalars():
            a.is_primary = False
    a = Address(id=new_id("adr"), customer_id=c.id, **body.model_dump())
    s.add(a)
    await s.commit()
    return addr_out(a)


@router.put("/v1/customers/me/addresses/{address_id}")
async def put_address(address_id: str, body: AddressIn, s: Session, user: CurrentUser = Depends(Cust)) -> dict:
    c = await _mine(s, user)
    a = await s.get(Address, address_id)
    if not a or a.customer_id != c.id:
        raise not_found("address")
    for k, v in body.model_dump().items():
        setattr(a, k, v)
    await s.commit()
    return addr_out(a)


@router.delete("/v1/customers/me/addresses/{address_id}", status_code=204)
async def del_address(address_id: str, s: Session, user: CurrentUser = Depends(Cust)) -> Response:
    c = await _mine(s, user)
    a = await s.get(Address, address_id)
    if not a or a.customer_id != c.id:
        raise not_found("address")
    await s.delete(a)
    await s.commit()
    return Response(status_code=204)


@router.get("/v1/customers/me/nominees")
async def get_nominees(s: Session, user: CurrentUser = Depends(Cust)) -> dict:
    c = await _mine(s, user)
    rows = (await s.execute(select(Nominee).where(Nominee.customer_id == c.id))).scalars().all()
    return {"nominees": [{"id": n.id, "name": n.name, "relationship": n.relationship, "dob": n.dob, "share_pct": float(n.share_pct)} for n in rows]}


@router.put("/v1/customers/me/nominees")
async def put_nominees(body: NomineeSet, s: Session, user: CurrentUser = Depends(Cust)) -> dict:
    total = sum(n.share_pct for n in body.nominees)
    if total != Decimal(100):
        raise ApiError(422, "NOMINEE_SHARE_TOTAL", "Nominee shares must total 100", f"Total is {total}",
                       [{"field": "nominees", "message": "shares must total 100", "code": "NOMINEE_SHARE_TOTAL"}])
    c = await _mine(s, user)
    await s.execute(delete(Nominee).where(Nominee.customer_id == c.id))
    for n in body.nominees:
        s.add(Nominee(id=new_id("nom"), customer_id=c.id, **n.model_dump()))
    await s.commit()
    return await get_nominees(s, user)


@router.post("/v1/customers/me/kyc", status_code=202)
async def submit_kyc(body: KycIn, request: Request, s: Session, user: CurrentUser = Depends(Cust)):
    async def run() -> dict:
        c = await _mine(s, user)
        if c.kyc_status == "VERIFIED":
            raise conflict("KYC_ALREADY_VERIFIED", "KYC already verified")
        rec = KycRecord(id=new_id("kyc"), customer_id=c.id, method=body.method, id_type=body.id_type, status="PENDING",
                        document_ref=body.document_id)
        if body.id_number:
            c.national_id_enc, c.national_id_last4 = encrypt(body.id_number), body.id_number[-4:]
        c.kyc_status = "PENDING"
        s.add(rec)
        emit(s, "customer.kyc.submitted.v1", {"customer_id": c.id, "user_id": c.user_id, "kyc_id": rec.id}, aggregate_id=c.id, actor_id=user.sub)
        if settings.KYC_AUTO_VERIFY:
            rec.status, rec.verified_at, c.kyc_status = "VERIFIED", utcnow(), "VERIFIED"
            emit(s, "customer.kyc.verified.v1", {"customer_id": c.id, "user_id": c.user_id, "level": "FULL"}, aggregate_id=c.id)
        await s.commit()
        return {"kyc_id": rec.id, "status": rec.status}

    return await idempotent(request, user.sub, 202, run)


@router.get("/v1/customers/me/consents")
async def get_consents(s: Session, user: CurrentUser = Depends(Cust)) -> dict:
    c = await _mine(s, user)
    rows = (await s.execute(select(Consent).where(Consent.customer_id == c.id))).scalars().all()
    return {"items": [{"purpose": r.purpose, "granted": r.granted, "policy_version": r.policy_version, "at": r.at} for r in rows]}


@router.put("/v1/customers/me/consents")
async def put_consents(body: ConsentList, s: Session, user: CurrentUser = Depends(Cust)) -> dict:
    c = await _mine(s, user)
    await s.execute(delete(Consent).where(Consent.customer_id == c.id))
    for i in body.items:
        s.add(Consent(id=new_id("cns"), customer_id=c.id, at=utcnow(), **i.model_dump()))
    await s.commit()
    return await get_consents(s, user)


@router.post("/v1/customers/me/erasure-requests", status_code=202)
async def erasure(body: ErasureIn, s: Session, user: CurrentUser = Depends(Cust)) -> dict:
    c = await _mine(s, user)
    if c.erasure_requested_at:
        raise conflict("ERASURE_ALREADY_REQUESTED", "Erasure already requested")
    c.erasure_requested_at = utcnow()
    emit(s, "customer.erasure.requested.v1", {"customer_id": c.id, "user_id": c.user_id, "due_by": ""}, aggregate_id=c.id, actor_id=user.sub)
    await s.commit()
    return {"message": "Erasure request recorded. Data under statutory retention will be restricted, not deleted.", "request_id": c.id}


STAFF_READ = require_roles("ADMIN", "SUPPORT", "UNDERWRITER", "CLAIMS_ADJUSTER", "CLAIMS_MANAGER")


@router.get("/v1/admin/customers")
async def admin_list(s: Session, q: str | None = None, kyc_status: str | None = None, limit: int = Query(20, ge=1, le=100),
                     cursor: str | None = None, _: CurrentUser = Depends(STAFF_READ)) -> dict:
    off = decode_cursor(cursor)
    stmt = select(Customer).order_by(Customer.created_at.desc())
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Customer.email.ilike(like), Customer.last_name.ilike(like), Customer.first_name.ilike(like)))
    if kyc_status:
        stmt = stmt.where(Customer.kyc_status == kyc_status)
    rows = (await s.execute(stmt.offset(off).limit(limit + 1))).scalars().all()
    return page([out(c) for c in rows[:limit]], off, limit, len(rows) > limit)


@router.get("/v1/admin/customers/{customer_id}")
async def admin_get(customer_id: str, s: Session, _: CurrentUser = Depends(STAFF_READ)) -> dict:
    c = await s.get(Customer, customer_id) or (await s.execute(select(Customer).where(Customer.user_id == customer_id))).scalar_one_or_none()
    if not c:
        raise not_found("customer")
    return out(c)


# ------------------------------------------------------------------ events
async def on_registered(s: AsyncSession, e: dict) -> None:
    d = e["data"]
    if d.get("user_type") != "CUSTOMER":
        return
    if (await s.execute(select(Customer).where(Customer.user_id == d["user_id"]))).scalar_one_or_none():
        return
    c = Customer(id=new_id("cus"), user_id=d["user_id"], first_name=d.get("first_name", ""), last_name=d.get("last_name", ""),
                 email=d["email"], phone_e164=d.get("phone_e164"))
    s.add(c)
    emit(s, "customer.customer.created.v1", {"customer_id": c.id, "user_id": c.user_id, "first_name": c.first_name,
         "last_name": c.last_name, "email": c.email, "phone_e164": c.phone_e164}, aggregate_id=c.id)


app = create_service_app(settings, title="Customer Service", routers=[router],
                         handlers={"identity.user.registered.v1": on_registered})
