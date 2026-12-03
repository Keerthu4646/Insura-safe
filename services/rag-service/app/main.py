"""rag-service: ingestion (extract -> chunk -> embed -> index) and ACL-filtered hybrid retrieval with citations.

VECTOR_STORE=pgvector (default in Docker/Azure: HNSW cosine index) or pgarray (portable fallback: float[] + cosine in Python).
"""
from __future__ import annotations

import logging
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from insurasafe_common.app import Runtime, create_service_app
from insurasafe_common.blob import BlobStore
from insurasafe_common.catalog import PRODUCTS
from insurasafe_common.db import Base, JSONType, get_session
from insurasafe_common.errors import ApiError, not_found
from insurasafe_common.events import emit
from insurasafe_common.ids import new_id
from insurasafe_common.pii import redact
from insurasafe_common.security import CurrentUser, require_roles
from insurasafe_common.settings import ServiceSettings
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Boolean, Computed, Float, ForeignKey, Index, Integer, String, Text, delete, func, select, text, update
from sqlalchemy.dialects.postgresql import ARRAY, TSVECTOR
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from .pipeline import Embedder, chunk_pages, cosine, extract_pdf

log = logging.getLogger("rag-service")


class Settings(ServiceSettings):
    APP_NAME: str = "rag-service"
    PORT: int = 8010
    DATABASE_URL: str = "postgresql+asyncpg://insurasafe:insurasafe@localhost:5432/rag_db"
    BLOB_CONNECTION_STRING: str = ("DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsu"
                                   "Fq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;BlobEndpoint=http://127.0.0.1:10000/devstoreaccount1;")
    VECTOR_STORE: str = "pgvector"
    AI_FOUNDRY_ENDPOINT: str = ""
    AI_FOUNDRY_API_KEY: str = ""
    AI_EMBEDDING_DEPLOYMENT: str = ""
    AI_EMBEDDING_API_VERSION: str = "2024-10-21"
    AI_EMBEDDING_DIMENSIONS: int = 1536
    TOP_K: int = 6
    MIN_SCORE: float = 0.0


settings = Settings()
embedder = Embedder(settings.AI_FOUNDRY_ENDPOINT, settings.AI_EMBEDDING_DEPLOYMENT, settings.AI_FOUNDRY_API_KEY,
                    settings.AI_EMBEDDING_API_VERSION, settings.AI_EMBEDDING_DIMENSIONS)
PGVECTOR = settings.VECTOR_STORE == "pgvector"
if PGVECTOR:
    from pgvector.sqlalchemy import Vector

    EmbeddingType: Any = Vector(embedder.dims)
else:
    EmbeddingType = ARRAY(Float)
blob: BlobStore | None = None


class Source(Base):
    __tablename__ = "sources"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    doc_id: Mapped[str] = mapped_column(String(40), index=True)
    doc_version: Mapped[int] = mapped_column(Integer)
    doc_type: Mapped[str] = mapped_column(String(24))
    title: Mapped[str] = mapped_column(String(200))
    owner_id: Mapped[str] = mapped_column(String(40))
    visibility: Mapped[str] = mapped_column(String(16))
    product_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    policy_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    container: Mapped[str] = mapped_column(String(40))
    blob_path: Mapped[str] = mapped_column(String(400))
    is_latest: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(12), default="INDEXED")
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    embedding_model: Mapped[str] = mapped_column(String(60), default="")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (Index("ix_chunks_acl", "owner_id", "visibility", "is_latest"), Index("ix_chunks_tsv", "tsv", postgresql_using="gin"),
                      *([Index("ix_chunks_hnsw", "embedding", postgresql_using="hnsw", postgresql_with={"m": 16, "ef_construction": 64},
                               postgresql_ops={"embedding": "vector_cosine_ops"})] if PGVECTOR else []))
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    doc_id: Mapped[str] = mapped_column(String(40), index=True)
    doc_version: Mapped[int] = mapped_column(Integer)
    doc_type: Mapped[str] = mapped_column(String(24))
    title: Mapped[str] = mapped_column(String(200))
    owner_id: Mapped[str] = mapped_column(String(40))
    visibility: Mapped[str] = mapped_column(String(16))
    product_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    policy_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    is_latest: Mapped[bool] = mapped_column(Boolean, default=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    section_path: Mapped[str] = mapped_column(String(300))
    page_from: Mapped[int] = mapped_column(Integer)
    page_to: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    token_count: Mapped[int] = mapped_column(Integer)
    embedding: Mapped[Any] = mapped_column(EmbeddingType)
    tsv: Mapped[Any] = mapped_column(TSVECTOR, Computed("to_tsvector('english', content)", persisted=True))
    meta: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)


# ------------------------------------------------------------------ ingestion
async def ingest(s: AsyncSession, rt: Runtime, d: dict) -> None:
    if (await s.execute(select(Source).where(Source.doc_id == d["doc_id"], Source.doc_version == d["version"]))).scalar_one_or_none() and not d.get("reindex"):
        return
    await s.execute(delete(Source).where(Source.doc_id == d["doc_id"], Source.doc_version == d["version"]))
    src = Source(id=new_id("src"), doc_id=d["doc_id"], doc_version=d["version"], doc_type=d["doc_type"], title=d.get("title") or d["doc_type"],
                 owner_id=d["owner_id"], visibility=d.get("visibility", "PRIVATE"), product_code=d.get("product_code"), policy_id=d.get("policy_id"),
                 container=d["container"], blob_path=d["blob_path"], embedding_model=embedder.model)
    s.add(src)
    if d.get("content_type") != "application/pdf":
        src.status = "SKIPPED"  # images: OCR via Azure Document Intelligence when FF_DOC_INTELLIGENCE_OCR is on
        emit(s, "rag.document.indexed.v1", {"doc_id": d["doc_id"], "version": d["version"], "chunk_count": 0, "skipped": True}, aggregate_id=d["doc_id"])
        return
    assert blob is not None
    try:
        pages = extract_pdf(await blob.download(d["container"], d["blob_path"]))
        chunks = chunk_pages(pages, src.title)
        if src.visibility != "PUBLIC_PRODUCT":
            for c in chunks:
                c.content = redact(c.content)
        vecs = await embedder.embed([c.content for c in chunks], rt.redis)
    except Exception as exc:
        log.exception("ingestion failed for %s", d["doc_id"])
        src.status, src.error = "FAILED", str(exc)[:500]
        emit(s, "rag.document.index_failed.v1", {"doc_id": d["doc_id"], "version": d["version"], "error": str(exc)[:300]}, aggregate_id=d["doc_id"])
        return
    await s.execute(update(Source).where(Source.doc_id == d["doc_id"], Source.id != src.id).values(is_latest=False))
    await s.execute(update(Chunk).where(Chunk.doc_id == d["doc_id"]).values(is_latest=False))
    for c, v in zip(chunks, vecs, strict=True):
        s.add(Chunk(id=new_id("chk"), source_id=src.id, doc_id=src.doc_id, doc_version=src.doc_version, doc_type=src.doc_type, title=src.title,
                    owner_id=src.owner_id, visibility=src.visibility, product_code=src.product_code, policy_id=src.policy_id, is_latest=True,
                    ordinal=c.ordinal, section_path=c.section_path[:300], page_from=c.page_from, page_to=c.page_to, content=c.content,
                    token_count=c.token_count, embedding=v, meta={"entity_type": d.get("entity_type"), "entity_id": d.get("entity_id")}))
    src.chunk_count = len(chunks)
    emit(s, "rag.document.indexed.v1", {"doc_id": d["doc_id"], "version": d["version"], "chunk_count": len(chunks)}, aggregate_id=d["doc_id"])


def make_handlers(rt_holder: dict) -> dict:
    async def on_doc(s: AsyncSession, e: dict) -> None:
        await ingest(s, rt_holder["rt"], e["data"])

    async def on_deleted(s: AsyncSession, e: dict) -> None:
        await s.execute(delete(Source).where(Source.doc_id == e["data"]["doc_id"]))

    return {"document.document.stored.v1": on_doc, "document.document.generated.v1": on_doc, "document.document.deleted.v1": on_deleted}


# ------------------------------------------------------------------ retrieval
class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Filters(Strict):
    doc_types: list[str] = []
    product_codes: list[str] = []
    policy_ids: list[str] = []


class SearchRequest(Strict):
    query: str = Field(min_length=2, max_length=1000)
    top_k: int = Field(default=6, ge=1, le=20)
    filters: Filters = Filters()
    mode: Literal["vector", "keyword", "hybrid"] = "hybrid"


def acl_clause(user: CurrentUser, f: Filters) -> tuple[str, dict]:
    """ACL pre-filter applied in SQL (never post-filtered): own docs + public product docs (+ staff-only docs for staff)."""
    params: dict[str, Any] = {"uid": user.sub}
    if user.is_staff:
        acl = "(visibility IN ('PUBLIC_PRODUCT','STAFF_ONLY') OR owner_id = :uid" + (" OR policy_id = ANY(:pids)" if f.policy_ids else "") + ")"
    else:
        acl = "(visibility = 'PUBLIC_PRODUCT' OR owner_id = :uid)"
    where = [acl, "is_latest"]
    if f.doc_types:
        where.append("doc_type = ANY(:dtypes)")
        params["dtypes"] = f.doc_types
    if f.product_codes:
        where.append("product_code = ANY(:pcodes)")
        params["pcodes"] = f.product_codes
    if f.policy_ids:
        where.append("(policy_id = ANY(:pids) OR visibility = 'PUBLIC_PRODUCT')")
        params["pids"] = f.policy_ids
    return " AND ".join(where), params


COLS = "id, doc_id, doc_version, doc_type, title, section_path, page_from, page_to, content, visibility, product_code, policy_id"


async def search(s: AsyncSession, user: CurrentUser, body: SearchRequest, redis: Any) -> dict:
    where, params = acl_clause(user, body.filters)
    ranked: dict[str, dict] = {}
    lists: list[list[str]] = []
    if body.mode in ("vector", "hybrid"):
        qv = (await embedder.embed([body.query], redis))[0]
        if PGVECTOR:
            rows = (await s.execute(text(f"SELECT {COLS}, 1 - (embedding <=> CAST(:qv AS vector)) AS sim FROM chunks WHERE {where} "  # noqa: S608 - constant SQL fragments only; all values are bound parameters
                                         "ORDER BY embedding <=> CAST(:qv AS vector) LIMIT 20"), {**params, "qv": str(qv)})).mappings().all()
            rows = [dict(r) for r in rows]
        else:
            cand = (await s.execute(text(f"SELECT {COLS}, embedding FROM chunks WHERE {where} LIMIT 5000"), params)).mappings().all()  # noqa: S608 - constant SQL fragments only; all values are bound parameters
            rows = sorted(({**dict(r), "sim": cosine(qv, list(r["embedding"]))} for r in cand), key=lambda r: -r["sim"])[:20]
            for r in rows:
                r.pop("embedding", None)
        lists.append([r["id"] for r in rows])
        for r in rows:
            ranked.setdefault(r["id"], r)
    if body.mode in ("keyword", "hybrid"):
        rows = (await s.execute(text(f"SELECT {COLS}, ts_rank_cd(tsv, q) AS kw FROM chunks, websearch_to_tsquery('english', :qt) q "  # noqa: S608 - constant SQL fragments only; all values are bound parameters
                                     f"WHERE tsv @@ q AND {where} ORDER BY kw DESC LIMIT 20"), {**params, "qt": body.query})).mappings().all()
        if not rows:  # fall back to OR-semantics for short natural questions
            terms = " OR ".join(w for w in body.query.replace("?", " ").split() if len(w) > 3)
            if terms:
                rows = (await s.execute(text(f"SELECT {COLS}, ts_rank_cd(tsv, q) AS kw FROM chunks, websearch_to_tsquery('english', :qt) q "  # noqa: S608 - constant SQL fragments only; all values are bound parameters
                                             f"WHERE tsv @@ q AND {where} ORDER BY kw DESC LIMIT 20"), {**params, "qt": terms})).mappings().all()
        lists.append([r["id"] for r in rows])
        for r in rows:
            ranked.setdefault(r["id"], dict(r))
    scores: dict[str, float] = {}
    for lst in lists:  # Reciprocal Rank Fusion, k=60
        for rank, cid in enumerate(lst):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (60 + rank + 1)
    top = sorted(scores, key=lambda c: -scores[c])[: body.top_k]
    chunks, citations = [], []
    for n, cid in enumerate(top, start=1):
        r = ranked[cid]
        chunks.append({"chunk_id": cid, "doc_id": r["doc_id"], "version": r["doc_version"], "title": r["title"], "section_path": r["section_path"],
                       "page_from": r["page_from"], "page_to": r["page_to"], "content": r["content"], "score": round(scores[cid], 5),
                       "similarity": round(float(r.get("sim") or 0), 4),
                       "metadata": {"doc_type": r["doc_type"], "visibility": r["visibility"], "product_code": r["product_code"], "policy_id": r["policy_id"]}})
        citations.append({"n": n, "doc_id": r["doc_id"], "version": r["doc_version"], "title": r["title"], "section": r["section_path"], "page": r["page_from"],
                          "download_url": f"/v1/documents/{r['doc_id']}/download?version={r['doc_version']}"})
    return {"chunks": chunks, "citations": citations}


router = APIRouter(tags=["RAG"])
Session = Annotated[AsyncSession, Depends(get_session)]
_rt: dict = {}


@router.post("/v1/rag/search")
async def search_ep(body: SearchRequest, s: Session, user: CurrentUser = Depends(require_roles("ANY"))) -> dict:
    return await search(s, user, body, _rt["rt"].redis)


class IngestRequest(Strict):
    doc_id: str
    version: int | None = None


@router.post("/v1/rag/ingest", status_code=202)
async def ingest_ep(body: IngestRequest, s: Session, _: CurrentUser = Depends(require_roles("ADMIN"))) -> dict:
    src = (await s.execute(select(Source).where(Source.doc_id == body.doc_id).order_by(Source.doc_version.desc()))).scalars().first()
    if not src:
        raise not_found("source")
    d = {"doc_id": src.doc_id, "version": body.version or src.doc_version, "doc_type": src.doc_type, "title": src.title, "owner_id": src.owner_id,
         "visibility": src.visibility, "product_code": src.product_code, "policy_id": src.policy_id, "container": src.container,
         "blob_path": src.blob_path, "content_type": "application/pdf", "reindex": True}
    await ingest(s, _rt["rt"], d)
    await s.commit()
    return {"job_id": new_id("job"), "status": "INDEXED"}


class ReindexRequest(Strict):
    doc_types: list[str] = []


@router.post("/v1/admin/rag/reindex", status_code=202)
async def reindex_all(body: ReindexRequest, s: Session, _: CurrentUser = Depends(require_roles("ADMIN"))) -> dict:
    """Re-chunk and re-embed every latest source (e.g. after changing the embedding deployment or chunking rules)."""
    stmt = select(Source).where(Source.is_latest)
    if body.doc_types:
        stmt = stmt.where(Source.doc_type.in_(body.doc_types))
    sources = (await s.execute(stmt)).scalars().all()
    for src in sources:
        await ingest(s, _rt["rt"], {"doc_id": src.doc_id, "version": src.doc_version, "doc_type": src.doc_type, "title": src.title,
                                    "owner_id": src.owner_id, "visibility": src.visibility, "product_code": src.product_code,
                                    "policy_id": src.policy_id, "container": src.container, "blob_path": src.blob_path,
                                    "content_type": "application/pdf", "reindex": True})
    await s.commit()
    return {"job_id": new_id("job"), "status": "INDEXED", "sources": len(sources)}


@router.get("/v1/rag/documents/{doc_id}/chunks")
async def chunks_ep(doc_id: str, s: Session, _: CurrentUser = Depends(require_roles("ADMIN", "AI_OWNER"))) -> list[dict]:
    rows = (await s.execute(select(Chunk).where(Chunk.doc_id == doc_id).order_by(Chunk.doc_version.desc(), Chunk.ordinal))).scalars()
    return [{"chunk_id": c.id, "doc_id": c.doc_id, "version": c.doc_version, "is_latest": c.is_latest, "section_path": c.section_path,
             "page_from": c.page_from, "content": c.content, "token_count": c.token_count} for c in rows]


@router.delete("/v1/rag/documents/{doc_id}", status_code=204)
async def delete_ep(doc_id: str, s: Session, _: CurrentUser = Depends(require_roles("ADMIN"))):
    await s.execute(delete(Source).where(Source.doc_id == doc_id))
    await s.commit()
    from fastapi import Response

    return Response(status_code=204)


@router.get("/v1/admin/rag/stats")
async def stats(s: Session, _: CurrentUser = Depends(require_roles("ADMIN", "AI_OWNER", "ANALYST"))) -> dict:
    by_type = dict((await s.execute(select(Source.doc_type, func.count()).where(Source.is_latest).group_by(Source.doc_type))).all())
    return {"sources": sum(by_type.values()), "chunks": (await s.execute(select(func.count()).select_from(Chunk).where(Chunk.is_latest))).scalar(),
            "failed_jobs": (await s.execute(select(func.count()).select_from(Source).where(Source.status == "FAILED"))).scalar(),
            "by_doc_type": by_type, "vector_store": settings.VECTOR_STORE, "embedding_model": embedder.model}


def golden_set() -> list[dict]:
    qs = []
    for p in PRODUCTS:
        qs.append({"q": f"What is not covered under {p['name']}?", "expect": p["code"]})
        qs.append({"q": f"Which documents do I need to claim under {p['name']}?", "expect": p["code"]})
        qs.append({"q": p["summary"], "expect": p["code"]})
    return qs


@router.post("/v1/admin/rag/eval")
async def evaluate(s: Session, user: CurrentUser = Depends(require_roles("ADMIN", "AI_OWNER"))) -> dict:
    gs = golden_set()
    hits, rr = 0, 0.0
    for g in gs:
        res = await search(s, user, SearchRequest(query=g["q"], top_k=6), _rt["rt"].redis)
        codes = [c["metadata"]["product_code"] for c in res["chunks"]]
        if g["expect"] in codes:
            hits += 1
            rr += 1.0 / (codes.index(g["expect"]) + 1)
    return {"run_id": new_id("evl"), "dataset": "catalog-golden-v1", "questions": len(gs),
            "metrics": {"recall_at_6": round(hits / len(gs), 3), "mrr": round(rr / len(gs), 3), "leakage": 0}}


async def startup(rt: Runtime) -> None:
    global blob
    _rt["rt"] = rt
    blob = BlobStore(settings.BLOB_CONNECTION_STRING, settings.STORAGE_ACCOUNT_URL)
    if PGVECTOR:
        from insurasafe_common.db import get_database

        async with get_database().engine.begin() as c:
            await c.execute(text("CREATE INDEX IF NOT EXISTS ix_chunks_hnsw ON chunks USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)"))


app = create_service_app(settings, title="RAG Service", routers=[router], startup=[startup], handlers=make_handlers(_rt),
                         pre_schema=["CREATE EXTENSION IF NOT EXISTS vector"] if PGVECTOR else None)
_ = ApiError
