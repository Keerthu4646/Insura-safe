"""analytics-service: event-sourced KPI read models + report exports (CSV/XLSX/PDF) to Blob `reports`."""
from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta
from decimal import Decimal
from statistics import median
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from insurasafe_common.app import Runtime, create_service_app
from insurasafe_common.blob import BlobStore
from insurasafe_common.db import Base, get_session
from insurasafe_common.errors import ApiError, conflict, not_found
from insurasafe_common.events import emit, short_type
from insurasafe_common.ids import d, new_id
from insurasafe_common.security import CurrentUser, require_roles
from insurasafe_common.settings import ServiceSettings
from insurasafe_common.web import idempotent
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Boolean, Date, DateTime, Integer, Numeric, String, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column


class Settings(ServiceSettings):
    APP_NAME: str = "analytics-service"
    PORT: int = 8013
    DATABASE_URL: str = "postgresql+asyncpg://insurasafe:insurasafe@localhost:5432/analytics_db"


settings = Settings()
blob: BlobStore | None = None


class FactQuote(Base):
    __tablename__ = "fact_quotes"
    quote_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    product_code: Mapped[str] = mapped_column(String(20))
    day: Mapped[date] = mapped_column(Date, index=True)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    accepted: Mapped[bool] = mapped_column(Boolean, default=False)


class FactPolicy(Base):
    __tablename__ = "fact_policies"
    policy_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    policy_no: Mapped[str] = mapped_column(String(24))
    product_code: Mapped[str] = mapped_column(String(20), index=True)
    line: Mapped[str] = mapped_column(String(24))
    day: Mapped[date] = mapped_column(Date, index=True)
    gwp: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    status: Mapped[str] = mapped_column(String(12))
    end_date: Mapped[date] = mapped_column(Date)
    renewal_due: Mapped[bool] = mapped_column(Boolean, default=False)
    renewed: Mapped[bool] = mapped_column(Boolean, default=False)


class FactPayment(Base):
    __tablename__ = "fact_payments"
    payment_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    purpose: Mapped[str] = mapped_column(String(16))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    kind: Mapped[str] = mapped_column(String(10), default="IN")  # IN | REFUND | PAYOUT


class FactClaim(Base):
    __tablename__ = "fact_claims"
    claim_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    claim_no: Mapped[str] = mapped_column(String(20))
    product_code: Mapped[str] = mapped_column(String(20))
    day: Mapped[date] = mapped_column(Date, index=True)
    amount_claimed: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    amount_approved: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    status: Mapped[str] = mapped_column(String(24))
    settled_day: Mapped[date | None] = mapped_column(Date, nullable=True)


class FactAi(Base):
    __tablename__ = "fact_ai"
    message_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    tokens: Mapped[int] = mapped_column(Integer)
    grounded: Mapped[bool] = mapped_column(Boolean)
    latency_ms: Mapped[int] = mapped_column(Integer)


class ReportRun(Base):
    __tablename__ = "report_runs"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    type: Mapped[str] = mapped_column(String(30))
    fmt: Mapped[str] = mapped_column(String(5))
    status: Mapped[str] = mapped_column(String(10))
    blob_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    requested_by: Mapped[str] = mapped_column(String(40))
    rows: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def _day(e: dict) -> date:
    return date.fromisoformat(e["time"][:10])


async def project(s: AsyncSession, e: dict) -> None:
    t, dt = short_type(e), e["data"]
    if t in ("quote.quote.created.v1", "quote.quote.recalculated.v1"):
        q = await s.get(FactQuote, dt["quote_id"]) or FactQuote(quote_id=dt["quote_id"], day=_day(e), product_code=dt["product_code"], total=0)
        q.total = d(dt["total_premium"])
        s.add(q)
    elif t == "quote.quote.accepted.v1":
        q = await s.get(FactQuote, dt["quote_id"])
        if q:
            q.accepted = True
    elif t == "policy.policy.issued.v1":
        if not await s.get(FactPolicy, dt["policy_id"]):
            s.add(FactPolicy(policy_id=dt["policy_id"], policy_no=dt["policy_no"], product_code=dt["product_code"], line=dt["line"], day=_day(e),
                             gwp=d(dt["total_premium"]), status="ACTIVE", end_date=date.fromisoformat(dt["end_date"])))
    elif t in ("policy.policy.cancelled.v1", "policy.policy.lapsed.v1", "policy.policy.renewal_due.v1"):
        p = await s.get(FactPolicy, dt["policy_id"])
        if p:
            if t.endswith("renewal_due.v1"):
                p.renewal_due = True
            else:
                p.status = "CANCELLED" if "cancelled" in t else "LAPSED"
    elif t == "payment.payment.succeeded.v1":
        s.add(FactPayment(payment_id=dt["payment_id"], day=_day(e), purpose=dt["purpose"], amount=d(dt["amount"]), kind="IN"))
    elif t == "payment.refund.completed.v1":
        s.add(FactPayment(payment_id=dt["refund_id"], day=_day(e), purpose="REFUND", amount=d(dt["amount"]), kind="REFUND"))
    elif t == "payment.payout.completed.v1":
        s.add(FactPayment(payment_id=dt["payout_id"], day=_day(e), purpose="CLAIM", amount=d(dt["amount"]), kind="PAYOUT"))
    elif t == "claims.claim.submitted.v1":
        if not await s.get(FactClaim, dt["claim_id"]):
            s.add(FactClaim(claim_id=dt["claim_id"], claim_no=dt["claim_no"], product_code=dt.get("product_code", ""), day=_day(e),
                            amount_claimed=d(dt["amount_claimed"]), status="SUBMITTED"))
    elif t.startswith("claims.claim."):
        c = await s.get(FactClaim, dt["claim_id"])
        if c:
            c.status = t.split(".")[2].upper()
            if t.endswith("approved.v1"):
                c.amount_approved = d(dt["amount_approved"])
            if t.endswith("settled.v1"):
                c.settled_day = _day(e)
    elif t == "ai.message.answered.v1":
        s.add(FactAi(message_id=dt["message_id"], day=_day(e), tokens=int(dt["tokens_in"]) + int(dt["tokens_out"]), grounded=bool(dt["grounded"]),
                     latency_ms=int(dt["latency_ms"])))


router = APIRouter(tags=["Analytics"])
Session = Annotated[AsyncSession, Depends(get_session)]


@router.get("/v1/admin/analytics/kpis")
async def kpis(s: Session, frm: date = Query(alias="from"), to: date = Query(), product_code: str | None = None,
               _: CurrentUser = Depends(require_roles("ANALYST", "ADMIN", "FINANCE", "SUPER_ADMIN"))) -> dict:
    def pf(stmt, col):
        return stmt.where(col == product_code) if product_code else stmt
    gwp = (await s.execute(pf(select(func.coalesce(func.sum(FactPolicy.gwp), 0)).where(FactPolicy.day.between(frm, to)), FactPolicy.product_code))).scalar()
    new_pol = (await s.execute(pf(select(func.count()).where(FactPolicy.day.between(frm, to)), FactPolicy.product_code))).scalar()
    in_force = (await s.execute(pf(select(func.count()).where(FactPolicy.status == "ACTIVE", FactPolicy.end_date >= date.today()), FactPolicy.product_code))).scalar()
    quotes = (await s.execute(pf(select(func.count()).where(FactQuote.day.between(frm, to)), FactQuote.product_code))).scalar()
    approved = (await s.execute(pf(select(func.coalesce(func.sum(FactClaim.amount_approved), 0)).where(FactClaim.day.between(frm, to)), FactClaim.product_code))).scalar()
    claims_n = (await s.execute(pf(select(func.count()).where(FactClaim.day.between(frm, to)), FactClaim.product_code))).scalar()
    tat = [(c.settled_day - c.day).days for c in (await s.execute(select(FactClaim).where(FactClaim.settled_day.is_not(None), FactClaim.day.between(frm, to)))).scalars()]
    due = (await s.execute(select(func.count()).where(FactPolicy.renewal_due))).scalar()
    renewed = (await s.execute(select(func.count()).where(FactPolicy.renewed))).scalar()
    ai_total = (await s.execute(select(func.count()).where(FactAi.day.between(frm, to)))).scalar()
    ai_g = (await s.execute(select(func.count()).where(FactAi.day.between(frm, to), FactAi.grounded))).scalar()
    by_product = [{"product_code": p, "policies": n, "gwp": f"{g:.2f}"} for p, n, g in (await s.execute(
        select(FactPolicy.product_code, func.count(), func.sum(FactPolicy.gwp)).where(FactPolicy.day.between(frm, to)).group_by(FactPolicy.product_code))).all()]
    return {"period": f"{frm}..{to}", "currency": settings.CURRENCY, "gwp": f"{gwp:.2f}", "policies_in_force": in_force, "new_policies": new_pol,
            "quotes": quotes, "quote_conversion_pct": round(new_pol * 100 / quotes, 1) if quotes else None, "claims": claims_n,
            "claims_paid_or_approved": f"{approved:.2f}", "loss_ratio_pct": round(float(approved) * 100 / float(gwp), 1) if gwp else None,
            "claim_tat_days_p50": median(tat) if tat else None, "renewal_ratio_pct": round(renewed * 100 / due, 1) if due else None,
            "ai_messages": ai_total, "ai_grounded_pct": round(ai_g * 100 / ai_total, 1) if ai_total else None, "by_product": by_product}


METRICS = {"gwp": (FactPolicy, FactPolicy.gwp, "sum"), "policies": (FactPolicy, FactPolicy.policy_id, "count"), "quotes": (FactQuote, FactQuote.quote_id, "count"),
           "claims": (FactClaim, FactClaim.claim_id, "count"), "premium_collected": (FactPayment, FactPayment.amount, "sum"), "ai_messages": (FactAi, FactAi.message_id, "count")}


@router.get("/v1/admin/analytics/timeseries")
async def timeseries(s: Session, metric: str, granularity: Literal["day", "week", "month"] = "day", frm: date = Query(alias="from"), to: date = Query(),
                     _: CurrentUser = Depends(require_roles("ANALYST", "ADMIN", "FINANCE", "SUPER_ADMIN"))) -> dict:
    if metric not in METRICS:
        raise ApiError(422, "METRIC_UNKNOWN", "Unknown metric", f"Use one of {', '.join(METRICS)}")
    model, col, agg = METRICS[metric]
    bucket = func.date_trunc(granularity, model.day)
    val = func.sum(col) if agg == "sum" else func.count(col)
    stmt = select(bucket, val).where(model.day.between(frm, to))
    if model is FactPayment:
        stmt = stmt.where(FactPayment.kind == "IN")
    rows = (await s.execute(stmt.group_by(bucket).order_by(bucket))).all()
    return {"metric": metric, "granularity": granularity, "points": [{"t": b.date().isoformat(), "v": float(v)} for b, v in rows]}


class ReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["GWP_BY_PRODUCT", "CLAIMS_REGISTER", "LOSS_RATIO", "RENEWALS_DUE", "AI_USAGE", "POLICY_REGISTER"]
    frm: date | None = None
    to: date | None = None
    format: Literal["CSV", "XLSX", "PDF"] = "CSV"


async def build_rows(s: AsyncSession, typ: str, frm: date, to: date) -> list[list[Any]]:
    if typ == "GWP_BY_PRODUCT":
        rows = (await s.execute(select(FactPolicy.product_code, func.count(), func.sum(FactPolicy.gwp)).where(FactPolicy.day.between(frm, to))
                                .group_by(FactPolicy.product_code).order_by(FactPolicy.product_code))).all()
        return [["Product", "Policies", "GWP"]] + [[p, n, f"{g:.2f}"] for p, n, g in rows]
    if typ == "CLAIMS_REGISTER":
        rows = (await s.execute(select(FactClaim).where(FactClaim.day.between(frm, to)).order_by(FactClaim.day))).scalars()
        return [["Claim no", "Product", "Reported", "Status", "Claimed", "Approved", "Settled"]] + [
            [c.claim_no, c.product_code, c.day, c.status, f"{c.amount_claimed:.2f}", f"{c.amount_approved:.2f}", c.settled_day or ""] for c in rows]
    if typ == "LOSS_RATIO":
        prem = dict((await s.execute(select(FactPolicy.product_code, func.sum(FactPolicy.gwp)).where(FactPolicy.day.between(frm, to)).group_by(FactPolicy.product_code))).all())
        cl = dict((await s.execute(select(FactClaim.product_code, func.sum(FactClaim.amount_approved)).where(FactClaim.day.between(frm, to)).group_by(FactClaim.product_code))).all())
        return [["Product", "GWP", "Claims approved", "Loss ratio %"]] + [[p, f"{prem.get(p, 0):.2f}", f"{cl.get(p, 0):.2f}",
                                                                           round(float(cl.get(p, 0)) * 100 / float(prem[p]), 1) if prem.get(p) else ""] for p in sorted(set(prem) | set(cl))]
    if typ == "RENEWALS_DUE":
        rows = (await s.execute(select(FactPolicy).where(FactPolicy.status == "ACTIVE", FactPolicy.end_date.between(date.today(), date.today() + timedelta(days=60))))).scalars()
        return [["Policy no", "Product", "Expires", "GWP"]] + [[p.policy_no, p.product_code, p.end_date, f"{p.gwp:.2f}"] for p in rows]
    if typ == "POLICY_REGISTER":
        rows = (await s.execute(select(FactPolicy).where(FactPolicy.day.between(frm, to)).order_by(FactPolicy.day))).scalars()
        return [["Policy no", "Product", "Line", "Issued", "Status", "Expires", "GWP"]] + [[p.policy_no, p.product_code, p.line, p.day, p.status, p.end_date, f"{p.gwp:.2f}"] for p in rows]
    rows = (await s.execute(select(FactAi.day, func.count(), func.sum(FactAi.tokens), func.avg(FactAi.latency_ms)).where(FactAi.day.between(frm, to)).group_by(FactAi.day))).all()
    return [["Day", "Messages", "Tokens", "Avg latency ms"]] + [[dd, n, t, round(float(lat or 0))] for dd, n, t, lat in rows]


def render(rows: list[list[Any]], fmt: str, title: str) -> tuple[bytes, str, str]:
    if fmt == "CSV":
        buf = io.StringIO()
        csv.writer(buf).writerows(rows)
        return buf.getvalue().encode(), "text/csv", "csv"
    if fmt == "XLSX":
        from openpyxl import Workbook
        from openpyxl.styles import Font

        wb = Workbook()
        ws = wb.active
        ws.title = title[:30]
        for r in rows:
            ws.append([str(x) if isinstance(x, date) else x for x in r])
        for c in ws[1]:
            c.font = Font(bold=True)
        out = io.BytesIO()
        wb.save(out)
        return out.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle
    from reportlab.lib import colors

    out = io.BytesIO()
    t = Table([[str(x) for x in r] for r in rows], repeatRows=1)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEFF"))]))
    SimpleDocTemplate(out, pagesize=landscape(A4), title=title).build([t])
    return out.getvalue(), "application/pdf", "pdf"


@router.post("/v1/admin/reports", status_code=202)
async def run_report(body: ReportRequest, request: Request, s: Session, user: CurrentUser = Depends(require_roles("ANALYST", "FINANCE", "COMPLIANCE", "ADMIN"))):
    async def run() -> dict:
        assert blob is not None
        frm, to = body.frm or date.today().replace(day=1), body.to or date.today()
        rows = await build_rows(s, body.type, frm, to)
        data, ct, ext = render(rows, body.format, body.type)
        r = ReportRun(id=new_id("rpt"), type=body.type, fmt=body.format, status="READY", requested_by=user.sub, rows=len(rows) - 1)
        r.blob_path = f"{settings.TENANT_ID}/{body.type.lower()}/{date.today():%Y/%m}/{r.id}.{ext}"
        await blob.upload("reports", r.blob_path, data, ct, {"report_id": r.id, "type": body.type})
        s.add(r)
        emit(s, "analytics.report.generated.v1", {"report_id": r.id, "blob_path": r.blob_path, "user_id": user.sub, "type": body.type}, aggregate_id=r.id, actor_id=user.sub)
        await s.commit()
        return r_out(r)

    return await idempotent(request, user.sub, 202, run)


def r_out(r: ReportRun) -> dict:
    return {"id": r.id, "type": r.type, "format": r.fmt, "status": r.status, "rows": r.rows, "blob_path": r.blob_path, "created_at": r.created_at}


@router.get("/v1/admin/reports")
async def list_reports(s: Session, _: CurrentUser = Depends(require_roles("ANALYST", "FINANCE", "COMPLIANCE", "ADMIN"))) -> dict:
    rows = (await s.execute(select(ReportRun).order_by(ReportRun.created_at.desc()).limit(50))).scalars()
    return {"items": [r_out(r) for r in rows], "next_cursor": None}


@router.get("/v1/admin/reports/{report_id}/download")
async def download(report_id: str, s: Session, mode: Literal["redirect", "json"] = "redirect",
                   _: CurrentUser = Depends(require_roles("ANALYST", "FINANCE", "COMPLIANCE", "ADMIN"))):
    r = await s.get(ReportRun, report_id)
    if not r:
        raise not_found("report")
    if r.status != "READY" or not r.blob_path:
        raise conflict("REPORT_NOT_READY", "Report is not ready")
    assert blob is not None
    url = await blob.sas_url("reports", r.blob_path, settings.SAS_TTL_SECONDS, r.blob_path.rsplit("/", 1)[-1])
    return {"url": url} if mode == "json" else RedirectResponse(url, status_code=302)


async def startup(rt: Runtime) -> None:
    global blob
    blob = BlobStore(settings.BLOB_CONNECTION_STRING, settings.STORAGE_ACCOUNT_URL, settings.BLOB_PUBLIC_ENDPOINT)


app = create_service_app(settings, title="Analytics Service", routers=[router], startup=[startup], handlers={
    "quote.*": project, "policy.policy.*": project, "payment.payment.succeeded.v1": project, "payment.refund.completed.v1": project,
    "payment.payout.completed.v1": project, "claims.*": project, "ai.message.answered.v1": project})
