"""RAG pipeline pieces: extract -> chunk -> embed (Azure AI Foundry or local hashing fallback)."""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
from dataclasses import dataclass
from typing import Any

import httpx

WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9'\-]*")
HEADING = re.compile(r"^(section\s+\d+|part\s+[ivx\d]+|\d+(\.\d+)*\s+[A-Z]|[A-Z][A-Za-z &/()-]{2,60}$)", re.I)
STOP = set("the a an of and or to in for on at by with is are be this that your you we our it as from any not".split())


def extract_pdf(data: bytes) -> list[str]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return [(p.extract_text() or "") for p in reader.pages]


@dataclass
class ChunkData:
    ordinal: int
    section_path: str
    page_from: int
    page_to: int
    content: str
    token_count: int


def chunk_pages(pages: list[str], title: str, target_words: int = 320, overlap_words: int = 48) -> list[ChunkData]:
    """Structure-aware chunking: tracks the current heading, keeps paragraphs whole, windows long sections with overlap."""
    blocks: list[tuple[str, int, str]] = []  # (section, page, text)
    section = title
    for pno, text in enumerate(pages, start=1):
        for raw in text.splitlines():
            line = raw.strip()
            if (not line or line.startswith("Page ") or "generated electronically" in line or line == "InsuraSafe"
                    or line.startswith("Reference:") or line == title or (pno == 1 and " | Version " in line)):
                continue
            if HEADING.match(line) and len(line.split()) <= 10 and not line.endswith("."):
                section = line
                continue
            blocks.append((section, pno, line))
    chunks: list[ChunkData] = []
    cur: list[str] = []
    cur_sec, p_from, p_to = None, 1, 1

    def flush() -> None:
        nonlocal cur
        if cur:
            text = " ".join(cur)
            chunks.append(ChunkData(len(chunks), cur_sec or title, p_from, p_to, f"{title} | {cur_sec}\n{text}", len(text.split())))
            cur = cur[-1:] if overlap_words and len(" ".join(cur[-1:]).split()) <= overlap_words else []

    for sec, pno, text in blocks:
        if sec != cur_sec:
            flush()
            cur = []
            cur_sec, p_from = sec, pno
        if len(" ".join(cur + [text]).split()) > target_words:
            flush()
            p_from = pno
        cur.append(text)
        p_to = pno
    flush()
    return chunks


class Embedder:
    """Azure AI Foundry / Azure OpenAI embeddings when configured; otherwise a deterministic local hashing embedder
    (lexical, 384-d) so the platform runs without cloud credentials."""

    def __init__(self, endpoint: str, deployment: str, api_key: str, api_version: str, dims: int) -> None:
        self.endpoint, self.deployment, self.api_key, self.api_version = endpoint.rstrip("/"), deployment, api_key, api_version
        self.remote = bool(endpoint and deployment)
        self.dims = dims if self.remote else 384
        self.model = f"azure:{deployment}" if self.remote else "local-hash-384"

    async def _token(self) -> dict[str, str]:
        if self.api_key:
            return {"api-key": self.api_key}
        from azure.identity.aio import DefaultAzureCredential

        async with DefaultAzureCredential() as cred:
            tok = await cred.get_token("https://cognitiveservices.azure.com/.default")
        return {"Authorization": f"Bearer {tok.token}"}

    async def embed(self, texts: list[str], redis: Any = None) -> list[list[float]]:
        out: list[list[float] | None] = [None] * len(texts)
        keys = [f"emb:{self.model}:{hashlib.sha256(t.encode()).hexdigest()}" for t in texts]
        if redis is not None:
            cached = await redis.mget(keys)
            for i, c in enumerate(cached):
                if c:
                    out[i] = json.loads(c)
        todo = [i for i, v in enumerate(out) if v is None]
        for start in range(0, len(todo), 16):
            batch = todo[start:start + 16]
            vecs = await self._remote([texts[i] for i in batch]) if self.remote else [self._local(texts[i]) for i in batch]
            for i, v in zip(batch, vecs, strict=True):
                out[i] = v
                if redis is not None:
                    await redis.set(keys[i], json.dumps(v), ex=30 * 86400)
        return [v for v in out if v is not None]

    async def _remote(self, texts: list[str]) -> list[list[float]]:
        url = f"{self.endpoint}/openai/deployments/{self.deployment}/embeddings?api-version={self.api_version}"
        async with httpx.AsyncClient(timeout=30) as c:
            for attempt in range(4):
                r = await c.post(url, headers=await self._token(), json={"input": texts})
                if r.status_code == 429 and attempt < 3:
                    import asyncio

                    await asyncio.sleep(2 ** attempt)
                    continue
                r.raise_for_status()
                return [d["embedding"] for d in sorted(r.json()["data"], key=lambda x: x["index"])]
        raise RuntimeError("embedding failed")

    def _local(self, text: str) -> list[float]:
        vec = [0.0] * 384
        words = [w.lower() for w in WORD.findall(text) if w.lower() not in STOP]
        feats = words + [f"{a}_{b}" for a, b in zip(words, words[1:], strict=False)]
        for f in feats:
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "big")
            stem = f[:6] if "_" not in f else f
            h2 = int.from_bytes(hashlib.blake2b(stem.encode(), digest_size=8).digest(), "big")
            vec[h % 384] += 1.0 if (h >> 9) & 1 else -1.0
            vec[h2 % 384] += 0.5 if (h2 >> 9) & 1 else -0.5
        n = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / n for x in vec]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=False))
