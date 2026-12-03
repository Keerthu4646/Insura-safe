"""audit-service: append-only, hash-chained audit log (GOV-AUD) with verification and WORM exports to Blob `audit-files`."""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import logging
from datetime import date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from insurasafe_common.app import Runtime, create_service_app
from insurasafe_common.blob import BlobStore
from insurasafe_common.db import Base, JSONType, get_database, get_session
from insurasafe_common.errors import ApiError
from insurasafe_common.events import emit, short_type
from insurasafe_common.ids import new_id, utcnow
from insurasafe_common.pii import redact_obj
from insurasafe_common.security import CurrentUser, require_roles
from insurasafe_common.settings import ServiceSettings
from insurasafe_common.web import decode_cursor, page
from pydantic import BaseModel, ConfigDict
from sqlalchemy import BigInteger, Date, DateTime, Integer, String, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

log = logging.getLogger("audit-service")
GENESIS = "0" * 64


class Settings(ServiceSettings):
    APP_NAME: str = "audit-service"
    PORT: int = 8012
    DATABASE_URL: str = "postgresql+asyncpg://insurasafe:insurasafe@localhost:5432/audit_db"


settings = Settings()
blob: BlobStore | None = None


class AuditEvent(Base):
    __tablename__ = "audit_events"
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(40), unique=True)
    occurred_at: Mapped[str] = mapped_column(String(40), index=True)  # ISO string, part of the hashed record
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actor_id: Mapped[str] = mapped_column(String(80), index=True)
    action: Mapped[str] = mapped_column(String(120), index=True)
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str] = mapped_column(String(80), index=True)
    correlation_id: Mapped[str] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(String(80))
    payload_redacted: Mapped[dict[str, Any]] = mapped_column(JSONType)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class Export(Base):
    __tablename__ = "exports"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    day: Mapped[date] = mapped_column(Date, unique=True)
    blob_path: Mapped[str] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64))
    records: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def canonical(rec: dict) -> str:
    return json.dumps(rec, sort_keys=True, separators=(",", ":"), default=str)


def record_of(a: AuditEvent) -> dict:
    return {"id": a.id, "occurred_at": a.occurred_at, "actor_id": a.actor_id, "action": a.action, "entity_type": a.entity_type,
            "entity_id": a.entity_id, "correlation_id": a.correlation_id, "source": a.source, "payload": a.payload_redacted}


async def append(s: AsyncSession, rec: dict) -> AuditEvent:
    await s.execute(text("SELECT pg_advisory_xact_lock(424242)"))  # single writer => strictly ordered chain
    if (await s.execute(select(AuditEvent.seq).where(AuditEvent.id == rec["id"]))).first():
        return None  # type: ignore[return-value]
    prev = (await s.execute(select(AuditEvent.hash).order_by(AuditEvent.seq.desc()).limit(1))).scalar() or GENESIS
    a = AuditEvent(id=rec["id"], occurred_at=rec["occurred_at"], actor_id=rec["actor_id"], action=rec["action"], entity_type=rec["entity_type"],
                   entity_id=rec["entity_id"], correlation_id=rec["correlation_id"], source=rec["source"], payload_redacted=rec["payload"], prev_hash=prev)
    a.hash = hashlib.sha256((prev + canonical(record_of(a))).encode()).hexdigest()
    s.add(a)
    await s.flush()
    return a


async def on_any(s: AsyncSession, e: dict) -> None:
    if short_type(e).startswith("audit."):
        return
    await append(s, {"id": e["id"], "occurred_at": e["time"], "actor_id": e.get("actorid", ""), "action": short_type(e),
                     "entity_type": short_type(e).split(".")[1] if "." in short_type(e) else "", "entity_id": e.get("aggregateid", ""),
                     "correlation_id": e.get("correlationid", ""), "source": e.get("source", ""), "payload": redact_obj(e.get("data", {}))})


def a_out(a: AuditEvent) -> dict:
    return {"seq": a.seq, **record_of(a), "payload_redacted": a.payload_redacted, "prev_hash": a.prev_hash, "hash": a.hash, "recorded_at": a.recorded_at}


router = APIRouter(tags=["Audit"])
Session = Annotated[AsyncSession, Depends(get_session)]
AUDIT = require_roles("AUDITOR", "COMPLIANCE")


@router.get("/v1/admin/audit/events")
async def search(s: Session, actor_id: str | None = None, action: str | None = None, entity_id: str | None = None, correlation_id: str | None = None,
                 frm: str | None = Query(None, alias="from"), to: str | None = None, limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
                 _: CurrentUser = Depends(AUDIT)) -> dict:
    off = decode_cursor(cursor)
    stmt = select(AuditEvent).order_by(AuditEvent.seq.desc())
    for col, val in ((AuditEvent.actor_id, actor_id), (AuditEvent.entity_id, entity_id), (AuditEvent.correlation_id, correlation_id)):
        if val:
            stmt = stmt.where(col == val)
    if action:
        stmt = stmt.where(AuditEvent.action.like(f"{action}%"))
    if frm:
        stmt = stmt.where(AuditEvent.occurred_at >= frm)
    if to:
        stmt = stmt.where(AuditEvent.occurred_at <= to)
    rows = (await s.execute(stmt.offset(off).limit(limit + 1))).scalars().all()
    return page([a_out(a) for a in rows[:limit]], off, limit, len(rows) > limit)


@router.get("/v1/admin/audit/verify")
async def verify(s: Session, from_seq: int | None = None, to_seq: int | None = None, _: CurrentUser = Depends(require_roles("AUDITOR"))) -> dict:
    stmt = select(AuditEvent).order_by(AuditEvent.seq)
    if from_seq:
        stmt = stmt.where(AuditEvent.seq >= from_seq)
    if to_seq:
        stmt = stmt.where(AuditEvent.seq <= to_seq)
    prev, first, last, n = None, None, None, 0
    for a in (await s.execute(stmt)).scalars():
        n += 1
        first = first or a.seq
        last = a.seq
        expected_prev = prev if prev is not None else a.prev_hash
        if a.prev_hash != expected_prev or hashlib.sha256((a.prev_hash + canonical(record_of(a))).encode()).hexdigest() != a.hash:
            emit(s, "audit.integrity.violation.v1", {"segment": f"{a.seq}", "expected_hash": a.hash}, aggregate_id=str(a.seq))
            await s.commit()
            return {"from_seq": first, "to_seq": a.seq, "checked": n, "valid": False, "first_broken_seq": a.seq}
        prev = a.hash
    return {"from_seq": first, "to_seq": last, "checked": n, "valid": True, "first_broken_seq": None}


class AuditRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str
    actor_id: str
    entity_type: str
    entity_id: str = ""
    correlation_id: str = ""
    payload: dict[str, Any] = {}


@router.post("/v1/internal/audit/records", status_code=201)
async def write(body: AuditRecord, s: Session, user: CurrentUser = Depends(require_roles("ANY"))) -> dict:
    a = await append(s, {"id": new_id("aud"), "occurred_at": utcnow().isoformat(), "actor_id": body.actor_id, "action": body.action,
                         "entity_type": body.entity_type, "entity_id": body.entity_id, "correlation_id": body.correlation_id,
                         "source": f"api:{user.sub}", "payload": redact_obj(body.payload)})
    await s.commit()
    return a_out(a)


async def export_day(day: date) -> dict | None:
    assert blob is not None
    async with get_database().sessionmaker() as s:
        if (await s.execute(select(Export).where(Export.day == day))).scalar_one_or_none():
            return None
        start, end = day.isoformat(), (day + timedelta(days=1)).isoformat()
        rows = (await s.execute(select(AuditEvent).where(AuditEvent.occurred_at >= start, AuditEvent.occurred_at < end).order_by(AuditEvent.seq))).scalars().all()
        data = gzip.compress("\n".join(canonical({**record_of(a), "seq": a.seq, "prev_hash": a.prev_hash, "hash": a.hash}) for a in rows).encode())
        path = f"{settings.TENANT_ID}/{day:%Y/%m/%d}/audit-{day:%Y%m%d}.jsonl.gz"
        res = await blob.upload("audit-files", path, data, "application/gzip", {"records": str(len(rows))})
        ex = Export(id=new_id("exp"), day=day, blob_path=path, sha256=res["sha256"], records=len(rows))
        s.add(ex)
        await s.commit()
        return {"id": ex.id, "date": day, "blob_path": path, "sha256": ex.sha256, "records": len(rows)}


@router.get("/v1/admin/audit/exports")
async def exports(s: Session, _: CurrentUser = Depends(require_roles("AUDITOR"))) -> list[dict]:
    rows = (await s.execute(select(Export).order_by(Export.day.desc()).limit(90))).scalars()
    return [{"id": e.id, "date": e.day, "blob_path": e.blob_path, "sha256": e.sha256, "records": e.records} for e in rows]


@router.post("/v1/admin/audit/exports", status_code=201)
async def export_now(day: date | None = None, _: CurrentUser = Depends(require_roles("AUDITOR"))) -> dict:
    res = await export_day(day or date.today() - timedelta(days=1))
    if res is None:
        raise ApiError(409, "EXPORT_EXISTS", "Export for this day already exists (WORM)")
    return res


async def startup(rt: Runtime) -> None:
    global blob
    blob = BlobStore(settings.BLOB_CONNECTION_STRING, settings.STORAGE_ACCOUNT_URL)
    async with get_database().engine.begin() as c:  # append-only enforcement at DB level (AC-AUD-02)
        await c.execute(text("""CREATE OR REPLACE FUNCTION audit_events_immutable() RETURNS trigger AS $$
            BEGIN RAISE EXCEPTION 'audit_events is append-only'; END; $$ LANGUAGE plpgsql"""))
        await c.execute(text("DROP TRIGGER IF EXISTS trg_audit_immutable ON audit_events"))
        await c.execute(text("CREATE TRIGGER trg_audit_immutable BEFORE UPDATE OR DELETE ON audit_events FOR EACH ROW EXECUTE FUNCTION audit_events_immutable()"))


async def export_job(rt: Runtime, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await export_day(date.today() - timedelta(days=1))
        except Exception:
            log.exception("audit export failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=3600)
        except TimeoutError:
            pass


app = create_service_app(settings, title="Audit Service", routers=[router], startup=[startup], background=[export_job], handlers={"*": on_any})
