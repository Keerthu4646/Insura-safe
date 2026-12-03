"""Request helpers: idempotency (Idempotency-Key), ETag/If-Match, cursor pagination, service-to-service HTTP client."""
from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from .errors import ApiError
from .events import correlation_id_var

_redis: Any = None
_service = "service"


def configure_web(redis: Any, service: str) -> None:
    global _redis, _service
    _redis, _service = redis, service


async def idempotent(request: Request, owner: str, status: int, fn: Callable[[], Awaitable[Any]]) -> JSONResponse:
    """Run `fn` once per Idempotency-Key (24 h). Same key + different body => 422 IDEMPOTENCY_KEY_REUSED."""
    key = request.headers.get("idempotency-key")
    if not key:
        raise ApiError(400, "IDEMPOTENCY_KEY_REQUIRED", "Idempotency-Key header is required")
    if not 8 <= len(key) <= 128:
        raise ApiError(400, "IDEMPOTENCY_KEY_INVALID", "Idempotency-Key must be 8-128 characters")
    body_hash = hashlib.sha256(await request.body()).hexdigest()
    rkey = f"idem:{_service}:{owner}:{key}"
    if _redis is not None:
        cached = await _redis.get(rkey)
        if cached:
            c = json.loads(cached)
            if c["hash"] != body_hash:
                raise ApiError(422, "IDEMPOTENCY_KEY_REUSED", "Idempotency-Key reused with a different request body")
            return JSONResponse(c["body"], status_code=c["status"], headers={"Idempotent-Replayed": "true"})
        if not await _redis.set(rkey + ":lock", "1", nx=True, ex=30):
            raise ApiError(409, "REQUEST_IN_PROGRESS", "A request with this Idempotency-Key is in progress")
    try:
        result = jsonable_encoder(await fn())
        if _redis is not None:
            await _redis.set(rkey, json.dumps({"hash": body_hash, "status": status, "body": result}), ex=86400)
        return JSONResponse(result, status_code=status)
    finally:
        if _redis is not None:
            await _redis.delete(rkey + ":lock")


def etag(version: int) -> str:
    return f'"v{version}"'


def check_if_match(request: Request, version: int) -> None:
    im = request.headers.get("if-match")
    if im is None:
        raise ApiError(428, "PRECONDITION_REQUIRED", "If-Match header is required")
    if im.strip() not in (etag(version), "*"):
        raise ApiError(412, "PRECONDITION_FAILED", "Resource was modified (ETag mismatch)")


def decode_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        return int(base64.urlsafe_b64decode(cursor.encode()).decode())
    except Exception as exc:
        raise ApiError(400, "INVALID_CURSOR", "Invalid cursor") from exc


def page(items: list[Any], offset: int, limit: int, has_more: bool) -> dict[str, Any]:
    nxt = base64.urlsafe_b64encode(str(offset + limit).encode()).decode() if has_more else None
    return {"items": items, "next_cursor": nxt}


class ServiceClient:
    """Typed-ish HTTP client to another service; forwards the caller's bearer token and correlation id."""

    def __init__(self, base_url: str, timeout: float = 5.0, retries: int = 1) -> None:
        self.base_url, self.timeout, self.retries = base_url.rstrip("/"), timeout, retries

    async def request(self, method: str, path: str, token: str = "", **kw: Any) -> Any:
        headers = kw.pop("headers", {}) or {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if correlation_id_var.get():
            headers["X-Correlation-Id"] = correlation_id_var.get()
        last: Exception | None = None
        attempts = self.retries + 1 if method in ("GET", "PUT", "DELETE") or "Idempotency-Key" in headers else 1
        for _ in range(attempts):
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as c:
                    r = await c.request(method, self.base_url + path, headers=headers, **kw)
                break
            except httpx.TimeoutException as exc:
                last = exc
            except httpx.HTTPError as exc:
                last = exc
        else:
            code = "UPSTREAM_TIMEOUT" if isinstance(last, httpx.TimeoutException) else "UPSTREAM_UNAVAILABLE"
            raise ApiError(503, code, "Dependency unavailable", f"{self.base_url}: {last}")
        if r.status_code >= 400:
            try:
                p = r.json()
                raise ApiError(r.status_code if r.status_code < 500 else 502, p.get("code", "UPSTREAM_ERROR"),
                               p.get("title", "Upstream error"), p.get("detail"), p.get("errors"))
            except ValueError as exc:
                raise ApiError(502, "UPSTREAM_ERROR", "Upstream error", r.text[:200]) from exc
        if r.status_code == 204 or not r.content:
            return None
        return r.json()

    async def get(self, path: str, token: str = "", **kw: Any) -> Any:
        return await self.request("GET", path, token, **kw)

    async def post(self, path: str, token: str = "", **kw: Any) -> Any:
        return await self.request("POST", path, token, **kw)
