"""document-service: uploads (guardian), generated PDFs, versioning in Azure Blob, SAS downloads, retention & legal hold."""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import RedirectResponse
from insurasafe_common.app import Runtime, create_service_app
from insurasafe_common.blob import BlobStore
from insurasafe_common.catalog import PRODUCTS, wording_sections
from insurasafe_common.db import Base, TimestampMixin, get_database, get_session
from insurasafe_common.errors import ApiError, conflict, not_found
from insurasafe_common.events import emit
from insurasafe_common.ids import new_id
from insurasafe_common.security import CurrentUser, require_roles
from insurasafe_common.settings import ServiceSettings
from insurasafe_common.web import decode_cursor, page
from pydantic import BaseModel, ConfigDict
from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, String, UniqueConstraint, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from . import pdf

log = logging.getLogger("document-service")


class Settings(ServiceSettings):
    APP_NAME: str = "document-service"
    PORT: int = 8009
    DATABASE_URL: str = "postgresql+asyncpg://insurasafe:insurasafe@localhost:5432/document_db"
    BLOB_CONNECTION_STRING: str = ("DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsu"
                                   "Fq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;BlobEndpoint=http://127.0.0.1:10000/devstoreaccount1;")
    MAX_UPLOAD_MB: int = 25
    SEED_PRODUCT_WORDINGS: bool = True


settings = Settings()
blob: BlobStore | None = None
CONTAINER_FOR = {"CLAIM": "claims", "POLICY": "policies", "QUOTE": "quotes", "PRODUCT": "policies"}
MAGIC = {b"%PDF-": "application/pdf", b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n\x1a\n": "image/png"}
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!"
DOC_TYPES = ["POLICY_SCHEDULE", "POLICY_WORDING", "CERTIFICATE", "ENDORSEMENT", "QUOTE", "RECEIPT", "RENEWAL_NOTICE", "GRACE_NOTICE",
             "LAPSE_NOTICE", "CANCELLATION_NOTICE", "INVOICE", "PREMIUM_STATEMENT", "CLAIM_EVIDENCE", "CLAIM_LETTER", "KYC", "BROCHURE", "REPORT", "OTHER"]


class Document(TimestampMixin, Base):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(40), index=True)
    entity_type: Mapped[str] = mapped_column(String(16))
    entity_id: Mapped[str] = mapped_column(String(40), index=True)
    doc_type: Mapped[str] = mapped_column(String(24))
    category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    visibility: Mapped[str] = mapped_column(String(16), default="PRIVATE")
    classification: Mapped[str] = mapped_column(String(4), default="C3")
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    legal_hold: Mapped[bool] = mapped_column(Boolean, default=False)
    retain_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    index_status: Mapped[str] = mapped_column(String(10), default="PENDING")
    product_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    policy_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(10), default="GENERATED")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DocumentVersion(Base):
    __tablename__ = "document_versions"
    __table_args__ = (UniqueConstraint("document_id", "version"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    container: Mapped[str] = mapped_column(String(40))
    blob_path: Mapped[str] = mapped_column(String(400), unique=True)
    blob_version_id: Mapped[str | None] = mapped_column(String(60), nullable=True)
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    content_type: Mapped[str] = mapped_column(String(60))
    file_name: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def doc_out(dc: Document, v: DocumentVersion | None = None) -> dict:
    return {"id": dc.id, "doc_type": dc.doc_type, "category": dc.category, "title": dc.title, "entity_type": dc.entity_type, "entity_id": dc.entity_id,
            "visibility": dc.visibility, "current_version": dc.current_version, "content_type": v.content_type if v else None,
            "size_bytes": v.size_bytes if v else None, "sha256": v.sha256 if v else None, "index_status": dc.index_status,
            "legal_hold": dc.legal_hold, "retain_until": dc.retain_until, "policy_id": dc.policy_id, "product_code": dc.product_code,
            "source": dc.source, "created_at": dc.created_at, "updated_at": dc.updated_at}


def ver_out(v: DocumentVersion) -> dict:
    return {"version": v.version, "container": v.container, "blob_path": v.blob_path, "sha256": v.sha256, "size_bytes": v.size_bytes,
            "content_type": v.content_type, "file_name": v.file_name, "created_by": v.created_by, "created_at": v.created_at}


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)[-80:] or "file"


async def store_version(s: AsyncSession, *, owner_id: str, entity_type: str, entity_id: str, doc_type: str, title: str, data: bytes,
                        content_type: str, file_name: str, actor: str, visibility: str = "PRIVATE", category: str | None = None,
                        product_code: str | None = None, policy_id: str | None = None, source: str = "GENERATED",
                        document_id: str | None = None, extra_event: dict | None = None) -> tuple[Document, DocumentVersion]:
    """Create a new document or a new version of an existing logical document; upload to Blob; emit event (REQ-NFR-02)."""
    assert blob is not None
    dc = await s.get(Document, document_id) if document_id else None
    if dc is None and source == "GENERATED":
        dc = (await s.execute(select(Document).where(Document.entity_type == entity_type, Document.entity_id == entity_id,
                                                     Document.doc_type == doc_type, Document.owner_id == owner_id))).scalars().first()
    if dc is None:
        keep_years = 1 if doc_type == "QUOTE" else 10
        dc = Document(id=new_id("doc"), owner_id=owner_id, entity_type=entity_type, entity_id=entity_id, doc_type=doc_type, category=category,
                      title=title, visibility=visibility, current_version=0, product_code=product_code, policy_id=policy_id, source=source,
                      classification="C1" if visibility == "PUBLIC_PRODUCT" else "C3", retain_until=date.today() + timedelta(days=365 * keep_years))
        s.add(dc)
        await s.flush()
    else:
        dc.title = title
    dc.current_version += 1
    dc.index_status = "PENDING"
    container = "generated-documents" if entity_type == "PAYMENT" or doc_type.endswith("NOTICE") else CONTAINER_FOR.get(entity_type, "generated-documents")
    path = f"{settings.TENANT_ID}/{entity_type.lower()}/{entity_id}/{doc_type.lower()}/{dc.id}/v{dc.current_version}/{_safe(file_name)}"
    meta = {"doc_id": dc.id, "doc_type": doc_type, "version": dc.current_version, "owner_id": owner_id, "classification": dc.classification,
            "generated_by": "document-service" if source == "GENERATED" else "upload"}
    res = await blob.upload(container, path, data, content_type, meta)
    v = DocumentVersion(id=new_id("dv"), document_id=dc.id, version=dc.current_version, container=container, blob_path=path,
                        blob_version_id=res["version_id"], sha256=res["sha256"], size_bytes=res["size"], content_type=content_type,
                        file_name=file_name, created_by=actor)
    s.add(v)
    etype = "document.document.generated.v1" if source == "GENERATED" else "document.document.stored.v1"
    emit(s, etype, {"doc_id": dc.id, "version": v.version, "container": container, "blob_path": path, "doc_type": doc_type, "title": title,
                    "owner_id": owner_id, "visibility": dc.visibility, "entity_type": entity_type, "entity_id": entity_id, "category": category,
                    "product_code": product_code, "policy_id": policy_id, "content_type": content_type, "source": source, **(extra_event or {})},
         aggregate_id=dc.id, actor_id=actor)
    return dc, v


router = APIRouter(tags=["Documents"])
Session = Annotated[AsyncSession, Depends(get_session)]


def guard_upload(data: bytes, filename: str, declared: str | None) -> str:
    """G-IN-02 upload guardian."""
    if len(data) == 0:
        raise ApiError(422, "EMPTY_FILE", "File is empty")
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise ApiError(413, "PAYLOAD_TOO_LARGE", f"Max {settings.MAX_UPLOAD_MB} MB")
    sniffed = next((ct for sig, ct in MAGIC.items() if data.startswith(sig)), None)
    if sniffed is None and data[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1"):
        sniffed = "image/heic"
    if sniffed is None:
        raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE", "Only PDF, JPEG, PNG or HEIC files are accepted (content check)")
    if EICAR in data:
        raise ApiError(422, "MALWARE_DETECTED", "The file failed the malware scan")
    if sniffed == "application/pdf" and (b"/JavaScript" in data or b"/JS " in data or b"/EmbeddedFile" in data or b"/Launch" in data):
        raise ApiError(422, "PDF_ACTIVE_CONTENT", "PDFs with scripts, launch actions or embedded files are not accepted")
    return sniffed


@router.post("/v1/documents", status_code=201)
async def upload(s: Session, file: UploadFile = File(...), doc_type: str = Form("CLAIM_EVIDENCE"), entity_type: Literal["CLAIM", "POLICY", "CUSTOMER", "QUOTE"] = Form(...),
                 entity_id: str = Form(..., max_length=40), title: str | None = Form(None), category: str | None = Form(None),
                 user: CurrentUser = Depends(require_roles("CUSTOMER", "CLAIMS_ADJUSTER", "CLAIMS_MANAGER", "ADMIN"))) -> dict:
    if doc_type not in ("CLAIM_EVIDENCE", "KYC", "OTHER", "ENDORSEMENT"):
        raise ApiError(422, "DOC_TYPE_NOT_UPLOADABLE", "This document type cannot be uploaded")
    data = await file.read()
    ct = guard_upload(data, file.filename or "upload", file.content_type)
    owner = user.sub
    dc, v = await store_version(s, owner_id=owner, entity_type=entity_type, entity_id=entity_id, doc_type=doc_type,
                                title=title or (file.filename or "Upload"), data=data, content_type=ct, file_name=file.filename or "upload",
                                actor=user.sub, category=(category or "OTHER").upper(), source="UPLOAD" if not user.is_staff else "STAFF",
                                extra_event={})
    await s.commit()
    return doc_out(dc, v)


def _visible(dc: Document, user: CurrentUser) -> bool:
    if dc.deleted_at:
        return False
    if dc.visibility == "PUBLIC_PRODUCT":
        return True
    if dc.visibility == "STAFF_ONLY":
        return user.is_staff
    return user.is_staff or dc.owner_id == user.sub


async def _doc(s: AsyncSession, doc_id: str, user: CurrentUser) -> Document:
    dc = await s.get(Document, doc_id)
    if not dc or not _visible(dc, user):
        raise not_found("document")
    return dc


@router.get("/v1/documents")
async def list_docs(s: Session, entity_type: str | None = None, entity_id: str | None = None, doc_type: str | None = None, policy_id: str | None = None,
                    include_public: bool = False, limit: int = Query(50, ge=1, le=100), cursor: str | None = None,
                    user: CurrentUser = Depends(require_roles("ANY"))) -> dict:
    off = decode_cursor(cursor)
    stmt = select(Document).where(Document.deleted_at.is_(None)).order_by(Document.updated_at.desc())
    if not user.is_staff:
        stmt = stmt.where(or_(Document.owner_id == user.sub, Document.visibility == "PUBLIC_PRODUCT") if include_public else Document.owner_id == user.sub)
    for col, val in ((Document.entity_type, entity_type), (Document.entity_id, entity_id), (Document.doc_type, doc_type), (Document.policy_id, policy_id)):
        if val:
            stmt = stmt.where(col == val)
    rows = (await s.execute(stmt.offset(off).limit(limit + 1))).scalars().all()
    return page([doc_out(x) for x in rows[:limit]], off, limit, len(rows) > limit)


@router.get("/v1/documents/{document_id}")
async def get_doc(document_id: str, s: Session, user: CurrentUser = Depends(require_roles("ANY"))) -> dict:
    dc = await _doc(s, document_id, user)
    v = (await s.execute(select(DocumentVersion).where(DocumentVersion.document_id == dc.id, DocumentVersion.version == dc.current_version))).scalar_one_or_none()
    return doc_out(dc, v)


@router.get("/v1/documents/{document_id}/versions")
async def versions(document_id: str, s: Session, user: CurrentUser = Depends(require_roles("ANY"))) -> list[dict]:
    dc = await _doc(s, document_id, user)
    rows = (await s.execute(select(DocumentVersion).where(DocumentVersion.document_id == dc.id).order_by(DocumentVersion.version.desc()))).scalars()
    return [ver_out(v) for v in rows]


@router.get("/v1/documents/{document_id}/download")
async def download(document_id: str, s: Session, version: int | None = None, mode: Literal["redirect", "json"] = "redirect",
                   user: CurrentUser = Depends(require_roles("ANY"))):
    dc = await _doc(s, document_id, user)
    v = (await s.execute(select(DocumentVersion).where(DocumentVersion.document_id == dc.id,
                                                       DocumentVersion.version == (version or dc.current_version)))).scalar_one_or_none()
    if not v:
        raise not_found("document_version")
    assert blob is not None
    url = await blob.sas_url(v.container, v.blob_path, settings.SAS_TTL_SECONDS, v.file_name)
    emit(s, "document.document.downloaded.v1", {"doc_id": dc.id, "version": v.version, "by": user.sub}, aggregate_id=dc.id, actor_id=user.sub)
    await s.commit()
    if mode == "json":
        return {"url": url, "expires_in": settings.SAS_TTL_SECONDS, "file_name": v.file_name}
    return RedirectResponse(url, status_code=302)


class LegalHold(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    reason: str


@router.post("/v1/admin/documents/{document_id}/legal-hold")
async def legal_hold(document_id: str, body: LegalHold, s: Session, user: CurrentUser = Depends(require_roles("ADMIN", "COMPLIANCE"))) -> dict:
    dc = await _doc(s, document_id, user)
    dc.legal_hold = body.enabled
    emit(s, "document.document.legal_hold_changed.v1", {"doc_id": dc.id, "enabled": body.enabled, "reason": body.reason}, aggregate_id=dc.id, actor_id=user.sub)
    await s.commit()
    return doc_out(dc)


@router.post("/v1/admin/documents/{document_id}/reindex", status_code=202)
async def reindex(document_id: str, s: Session, user: CurrentUser = Depends(require_roles("ADMIN"))) -> dict:
    dc = await _doc(s, document_id, user)
    v = (await s.execute(select(DocumentVersion).where(DocumentVersion.document_id == dc.id, DocumentVersion.version == dc.current_version))).scalar_one()
    dc.index_status = "PENDING"
    emit(s, "document.document.generated.v1" if dc.source == "GENERATED" else "document.document.stored.v1",
         {"doc_id": dc.id, "version": v.version, "container": v.container, "blob_path": v.blob_path, "doc_type": dc.doc_type, "title": dc.title,
          "owner_id": dc.owner_id, "visibility": dc.visibility, "entity_type": dc.entity_type, "entity_id": dc.entity_id, "category": dc.category,
          "product_code": dc.product_code, "policy_id": dc.policy_id, "content_type": v.content_type, "source": dc.source, "reindex": True},
         aggregate_id=dc.id, actor_id=user.sub)
    await s.commit()
    return {"message": "Re-indexing requested"}


@router.delete("/v1/admin/documents/{document_id}", status_code=204)
async def delete_doc(document_id: str, s: Session, user: CurrentUser = Depends(require_roles("ADMIN", "COMPLIANCE"))):
    dc = await _doc(s, document_id, user)
    if dc.legal_hold:
        raise conflict("LEGAL_HOLD", "Document is under legal hold")  # AC-DOC-04
    if dc.retain_until and dc.retain_until > date.today():
        raise conflict("RETENTION_ACTIVE", f"Document must be retained until {dc.retain_until}")
    dc.deleted_at = func.now()
    emit(s, "document.document.deleted.v1", {"doc_id": dc.id}, aggregate_id=dc.id, actor_id=user.sub)
    await s.commit()
    from fastapi import Response

    return Response(status_code=204)


@router.get("/v1/admin/documents")
async def admin_docs(s: Session, doc_type: str | None = None, index_status: str | None = None, q: str | None = None,
                     limit: int = Query(50, ge=1, le=100), _: CurrentUser = Depends(require_roles("ADMIN", "COMPLIANCE", "SUPPORT"))) -> dict:
    stmt = select(Document).where(Document.deleted_at.is_(None)).order_by(Document.updated_at.desc()).limit(limit)
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type)
    if index_status:
        stmt = stmt.where(Document.index_status == index_status)
    if q:
        stmt = stmt.where(Document.title.ilike(f"%{q}%"))
    return {"items": [doc_out(x) for x in (await s.execute(stmt)).scalars()], "next_cursor": None}


@router.get("/v1/admin/document-templates")
async def templates(_: CurrentUser = Depends(require_roles("ADMIN"))) -> dict:
    return {"items": [{"code": t, "doc_type": t, "version": 1, "status": "ACTIVE", "engine": "reportlab-layout"} for t in
                      ["QUOTE", "POLICY_SCHEDULE", "ENDORSEMENT", "RECEIPT", "RENEWAL_NOTICE", "GRACE_NOTICE", "LAPSE_NOTICE",
                       "CANCELLATION_NOTICE", "CLAIM_LETTER", "POLICY_WORDING"]], "next_cursor": None}


# ------------------------------------------------------------------ generators (event handlers)
def _m(amount: Any, cur: str) -> str:
    try:
        return f"{cur} {float(amount):,.2f}"
    except (TypeError, ValueError):
        return f"{cur} {amount}"


def _kv(dt: dict) -> list[tuple[str, str]]:
    return [(k.replace("_", " ").capitalize(), ", ".join(map(str, v)) if isinstance(v, list) else str(v)) for k, v in dt.items() if v not in (None, "", [])]


async def gen_quote(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    pr = dt["premium"]
    rows = [["Component", "Amount"], ["Base premium", _m(pr["base_premium"], pr["currency"])]]
    rows += [[f"Loading: {x['code']}", _m(x["amount"], pr["currency"])] for x in pr.get("loadings", [])]
    rows += [[f"Rider: {x['code']}", _m(x["amount"], pr["currency"])] for x in pr.get("riders", [])]
    rows += [[f"Discount: {x['code']}", "-" + _m(x["amount"], pr["currency"])] for x in pr.get("discounts", [])]
    rows += [["Net premium", _m(pr["net_premium"], pr["currency"])]] + [[f"Tax: {t['code']} {t['rate_pct']}%", _m(t["amount"], pr["currency"])] for t in pr.get("taxes", [])]
    rows += [["Total premium payable", _m(pr["total_premium"], pr["currency"])]]
    data = pdf.render(f"Quotation - {dt['product_name']}", f"Quote {dt['quote_id']} version {dt['version']}, valid until {dt['valid_until']}", [
        ("Quote summary", [[("Product", f"{dt['product_name']} ({dt['product_code']})"), ("Sum insured", _m(dt["sum_insured"], pr["currency"])),
                            ("Term", f"{dt['term_years']} year(s)"), ("Payment plan", dt["payment_plan"]), ("Riders", ", ".join(dt["riders"]) or "None"),
                            ("Valid until", dt["valid_until"]), ("Rules version", pr.get("ruleset_version", ""))]]),
        ("Risk details provided", [_kv(dt["risk_details"]) or "None"]),
        ("Premium breakdown", [rows]),
        ("How this premium was calculated", pr.get("explanations", [])),
        ("Important", ["This quotation is based on the information you provided. Incorrect or incomplete information may affect cover or claims.",
                       "The premium is guaranteed until the validity date shown above."])], reference=dt["quote_id"])
    await store_version(s, owner_id=dt["customer_id"], entity_type="QUOTE", entity_id=dt["quote_id"], doc_type="QUOTE",
                        title=f"Quote {dt['quote_id'][-8:]} - {dt['product_name']}", data=data, content_type="application/pdf",
                        file_name=f"quote-{dt['quote_id']}-v{dt['version']}.pdf", actor="svc:document-service", product_code=dt["product_code"])


def _schedule_pdf(dt: dict, title: str, extra: list[pdf.Section] | None = None) -> bytes:
    cur = dt["currency"]
    covers = [["Cover", "Included"]] + [[c["name"], "Mandatory" if c.get("mandatory") else "Optional"] for c in dt.get("coverages", [])]
    return pdf.render(title, f"Policy {dt['policy_no']} - {dt['product_name']}", [
        ("Policyholder and period", [[("Policy number", dt["policy_no"]), ("Policyholder", dt.get("customer_name") or dt["customer_id"]),
                                      ("Product", f"{dt['product_name']} ({dt['product_code']})"), ("Period of insurance", f"{dt['start_date']} to {dt['end_date']} (both days inclusive)"),
                                      ("Status", dt.get("status", "ACTIVE"))]]),
        ("Sum insured and premium", [[("Sum insured", _m(dt["sum_insured"], cur)), ("Net premium", _m(dt["net_premium"], cur)),
                                      ("Total premium (incl. taxes)", _m(dt["total_premium"], cur)), ("Payment plan", dt["payment_plan"]),
                                      ("Riders / add-ons", ", ".join(dt.get("riders", [])) or "None")]]),
        ("Covers", [covers]),
        ("Insured details", [_kv(dt.get("insured_details", {})) or "None"]),
        ("Special exclusions or conditions", dt.get("exclusions") or ["None beyond the policy wording."]),
        *(extra or []),
        ("Important", ["This schedule must be read together with the policy wording for this product.",
                       "To make a claim, use the InsuraSafe app or portal and quote your policy number."])], reference=dt["policy_no"])


async def gen_policy(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    endorsed = e["type"].endswith("endorsed.v1")
    extra = [("Endorsement", [[("Endorsement no.", str(dt.get("endorsement_seq"))), ("Type", dt.get("endorsement_type", "")),
                                ("Premium change", _m(dt.get("premium_delta", 0), dt["currency"]))]])] if endorsed else None
    data = _schedule_pdf(dt, "Policy Schedule", extra)
    await store_version(s, owner_id=dt["customer_id"], entity_type="POLICY", entity_id=dt["policy_id"], doc_type="POLICY_SCHEDULE",
                        title=f"Policy Schedule {dt['policy_no']}", data=data, content_type="application/pdf",
                        file_name=f"schedule-{dt['policy_no']}.pdf", actor="svc:document-service", product_code=dt["product_code"], policy_id=dt["policy_id"])
    if dt.get("line") == "MOTOR" and not endorsed:
        cert = pdf.render("Certificate of Insurance", f"{dt['product_name']}", [("Certificate", [[("Policy number", dt["policy_no"]),
                          ("Registration no.", dt.get("insured_details", {}).get("registration_no", "")), ("Valid", f"{dt['start_date']} to {dt['end_date']}"),
                          ("Insured", dt.get("customer_name", ""))]])], reference=dt["policy_no"])
        await store_version(s, owner_id=dt["customer_id"], entity_type="POLICY", entity_id=dt["policy_id"], doc_type="CERTIFICATE",
                            title=f"Certificate of Insurance {dt['policy_no']}", data=cert, content_type="application/pdf",
                            file_name=f"certificate-{dt['policy_no']}.pdf", actor="svc:document-service", product_code=dt["product_code"], policy_id=dt["policy_id"])


async def gen_notice(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    t = e["type"]
    if "policy_no" not in dt:
        return
    if t.endswith("renewal_due.v1"):
        kind, title, text = "RENEWAL_NOTICE", "Renewal Notice", [f"Your policy {dt['policy_no']} expires on {dt['end_date']}.",
                                                                  "Renew before the expiry date to keep continuity benefits such as no-claim bonus and waiting-period credit.",
                                                                  "You can renew in the app under My Policies > Renew."]
    elif t.endswith("lapsed.v1"):
        kind, title, text = "LAPSE_NOTICE", "Lapse Notice", [f"Your policy {dt['policy_no']} has lapsed because premium was not received within the grace period.",
                                                             "Claims for losses after the lapse date are not covered. Contact us to discuss reinstatement."]
    elif t.endswith("cancelled.v1"):
        kind, title, text = "CANCELLATION_NOTICE", "Cancellation Confirmation", [f"Policy {dt['policy_no']} has been cancelled effective {dt.get('effective_date')}.",
                                                                                 f"Reason: {dt.get('reason')}. Refund: {_m(dt.get('refund_amount', 0), dt.get('currency', ''))} will be credited to the original payment method."]
    else:
        return
    data = pdf.render(title, f"Policy {dt['policy_no']}", [("Notice", text)], reference=dt["policy_no"])
    await store_version(s, owner_id=dt["customer_id"], entity_type="POLICY", entity_id=dt["policy_id"], doc_type=kind, title=f"{title} {dt['policy_no']}",
                        data=data, content_type="application/pdf", file_name=f"{kind.lower()}-{dt['policy_no']}.pdf", actor="svc:document-service",
                        product_code=dt.get("product_code"), policy_id=dt["policy_id"])


async def gen_receipt(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    data = pdf.render("Premium Receipt", f"Receipt {dt['receipt_no']}", [("Payment details", [[("Receipt number", dt["receipt_no"]),
                      ("Amount received", _m(dt["amount"], dt["currency"])), ("Purpose", dt["purpose"].replace("_", " ").title()),
                      ("Description", dt.get("description", "")), ("Payment method", dt.get("method", "")), ("Payment reference", dt["payment_id"]),
                      ("Date", e["time"][:10])]])], reference=dt["receipt_no"])
    await store_version(s, owner_id=dt["customer_id"], entity_type="PAYMENT", entity_id=dt["payment_id"], doc_type="RECEIPT",
                        title=f"Receipt {dt['receipt_no']}", data=data, content_type="application/pdf", file_name=f"receipt-{dt['receipt_no']}.pdf",
                        actor="svc:document-service", policy_id=dt.get("policy_id"))


async def gen_claim_letter(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    t = e["type"]
    cur = dt.get("currency", "")
    if t.endswith("approved.v1"):
        body = [f"We are pleased to inform you that claim {dt['claim_no']} under policy {dt['policy_no']} has been {dt['decision'].replace('_', ' ').lower()}.",
                f"Amount claimed: {_m(dt['amount_claimed'], cur)}. Amount approved: {_m(dt['amount_approved'], cur)}.",
                f"Basis: {', '.join(dt.get('reason_codes', []))}. Payment will be made to your registered bank account."]
        title = "Claim Approval Letter"
    elif t.endswith("rejected.v1"):
        body = [f"After careful review, claim {dt['claim_no']} under policy {dt['policy_no']} cannot be paid.",
                f"Reason(s): {', '.join(r.replace('_', ' ').lower() for r in dt.get('reason_codes', []))}.", dt.get("notes") or "",
                "If you disagree with this decision you may raise a grievance in the app within 30 days."]
        title = "Claim Decision Letter"
    else:
        body = [f"Claim {dt['claim_no']} has been settled. {_m(dt['amount'], cur)} has been paid (payout reference {dt['payout_id']})."]
        title = "Claim Settlement Letter"
    data = pdf.render(title, f"Claim {dt['claim_no']}", [("Decision", [b for b in body if b])], reference=dt["claim_no"])
    await store_version(s, owner_id=dt["customer_id"], entity_type="CLAIM", entity_id=dt["claim_id"], doc_type="CLAIM_LETTER", title=f"{title} {dt['claim_no']}",
                        data=data, content_type="application/pdf", file_name=f"claim-letter-{dt['claim_no']}.pdf", actor="svc:document-service")


async def gen_invoice(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    data = pdf.render("Premium Invoice", f"Invoice {dt['invoice_no']}", [("Invoice", [[("Invoice number", dt["invoice_no"]),
                      ("Description", dt["description"]), ("Amount due now", _m(dt["amount"], dt["currency"])), ("Annual premium", _m(dt["annual_total"], dt["currency"])),
                      ("Payment plan", dt["plan"]), ("Due by", dt["due_date"]), ("Proposal", dt["reference_id"])]]),
                      ("How to pay", ["Pay securely in the InsuraSafe app under Payments. Your policy is issued as soon as the payment is confirmed."])],
                      reference=dt["invoice_no"])
    await store_version(s, owner_id=dt["customer_id"], entity_type="PAYMENT", entity_id=dt["invoice_id"], doc_type="INVOICE",
                        title=f"Invoice {dt['invoice_no']}", data=data, content_type="application/pdf", file_name=f"invoice-{dt['invoice_no']}.pdf",
                        actor="svc:document-service")


async def gen_statement(s: AsyncSession, e: dict) -> None:
    dt = e["data"]
    rows = [["#", "Due date", "Amount", "Status"]] + [[str(i["seq"]), i["due_date"], _m(i["amount"], dt["currency"]), i["status"]] for i in dt["instalments"]]
    data = pdf.render("Premium Statement", f"Policy {dt.get('policy_no') or dt['policy_id']} - {dt['plan'].replace('_', ' ').lower()} plan", [
        ("Summary", [[("Total premium", _m(dt["total"], dt["currency"])), ("Instalments", str(len(dt["instalments"]))), ("Payment plan", dt["plan"])]]),
        ("Schedule", [rows]),
        ("Grace period", ["A grace period of 30 days (15 days for monthly mode) applies after each due date."])], reference=dt.get("policy_no", ""))
    await store_version(s, owner_id=dt["customer_id"], entity_type="POLICY", entity_id=dt["policy_id"], doc_type="PREMIUM_STATEMENT",
                        title=f"Premium Statement {dt.get('policy_no', '')}".strip(), data=data, content_type="application/pdf",
                        file_name=f"premium-statement-{dt.get('policy_no') or dt['policy_id']}.pdf", actor="svc:document-service", policy_id=dt["policy_id"])


async def on_indexed(s: AsyncSession, e: dict) -> None:
    dc = await s.get(Document, e["data"]["doc_id"])
    if dc:
        dc.index_status = "INDEXED" if e["type"].endswith("indexed.v1") else "FAILED"


async def startup(rt: Runtime) -> None:
    global blob
    blob = BlobStore(settings.BLOB_CONNECTION_STRING, settings.STORAGE_ACCOUNT_URL, settings.BLOB_PUBLIC_ENDPOINT)
    await blob.ensure_containers()
    if not settings.SEED_PRODUCT_WORDINGS:
        return
    async with get_database().sessionmaker() as s:
        have = set((await s.execute(select(Document.entity_id).where(Document.doc_type == "POLICY_WORDING"))).scalars())
        for p in PRODUCTS:
            if p["code"] in have:
                continue
            data = pdf.render(f"{p['name']} - Policy Wording", f"Product {p['code']} | Version 2026.1", wording_sections(p), reference=p["code"])
            await store_version(s, owner_id="system", entity_type="PRODUCT", entity_id=p["code"], doc_type="POLICY_WORDING",
                                title=f"{p['name']} Policy Wording", data=data, content_type="application/pdf", file_name=f"wording-{p['code']}.pdf",
                                actor="svc:document-service", visibility="PUBLIC_PRODUCT", product_code=p["code"])
        if "UW-GUIDE" not in have:
            data = pdf.render("Underwriting & Claims Desk Guide (internal)", "Staff only", [
                ("Decision bands", ["Risk score 0-39 auto-approve, 40-69 refer to underwriter (SLA 2 business days), 70+ decline (customer may request review)."]),
                ("Hard rules", ["KYC must be verified before issuance.", "Sanctions or PEP hit: decline and escalate to compliance.",
                                "Duplicate active policy for the same risk: refer."]),
                ("Claims routing", ["Fraud score below 20 and amount within fast-track limit: fast track.", "Fraud score 60 or more: SIU, manager decision only.",
                                    "Amounts above your authority limit need a second approver."])])
            await store_version(s, owner_id="system", entity_type="PRODUCT", entity_id="UW-GUIDE", doc_type="POLICY_WORDING",
                                title="Underwriting & Claims Desk Guide", data=data, content_type="application/pdf", file_name="uw-guide.pdf",
                                actor="svc:document-service", visibility="STAFF_ONLY")
        await s.commit()


app = create_service_app(settings, title="Document Service", routers=[router], startup=[startup], handlers={
    "quote.quote.created.v1": gen_quote, "quote.quote.recalculated.v1": gen_quote,
    "policy.policy.issued.v1": gen_policy, "policy.policy.endorsed.v1": gen_policy,
    "policy.policy.renewal_due.v1": gen_notice, "policy.policy.lapsed.v1": gen_notice, "policy.policy.cancelled.v1": gen_notice,
    "payment.payment.succeeded.v1": gen_receipt, "payment.invoice.issued.v1": gen_invoice, "payment.schedule.created.v1": gen_statement,
    "claims.claim.approved.v1": gen_claim_letter, "claims.claim.rejected.v1": gen_claim_letter, "claims.claim.settled.v1": gen_claim_letter,
    "rag.document.indexed.v1": on_indexed, "rag.document.index_failed.v1": on_indexed,
})
_ = DOC_TYPES
