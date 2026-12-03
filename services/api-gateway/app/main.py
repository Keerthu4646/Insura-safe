"""api-gateway: single public entry point — routing, JWT verification, rate limiting, size limits, circuit breaking, streaming proxy."""
from __future__ import annotations

import hashlib
import time
from http.cookiejar import CookieJar, DefaultCookiePolicy
import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from insurasafe_common.app import create_service_app
from insurasafe_common.errors import ApiError
from insurasafe_common.security import CurrentUser, JwtVerifier, require_roles
from insurasafe_common.settings import ServiceSettings
from starlette.background import BackgroundTask


class Settings(ServiceSettings):
    APP_NAME: str = "api-gateway"
    PORT: int = 8000
    RATE_LIMIT_ANON_RPM: int = 120
    RATE_LIMIT_USER_RPM: int = 600
    MAX_BODY_MB: int = 10
    MAX_UPLOAD_MB: int = 25
    UPSTREAM_TIMEOUT_S: float = 30


settings = Settings()
S = settings
ROUTES: list[tuple[str, str]] = sorted([
    ("/v1/auth", S.IDENTITY_URL), ("/v1/users", S.IDENTITY_URL), ("/v1/admin/users", S.IDENTITY_URL), ("/.well-known", S.IDENTITY_URL),
    ("/v1/customers", S.CUSTOMER_URL), ("/v1/admin/customers", S.CUSTOMER_URL),
    ("/v1/products", S.POLICY_URL), ("/v1/proposals", S.POLICY_URL), ("/v1/admin/policies", S.POLICY_URL),
    ("/v1/quotes", S.QUOTE_URL),
    ("/v1/premium", S.PREMIUM_URL), ("/v1/admin/rulesets", S.PREMIUM_URL), ("/v1/risk", S.PREMIUM_URL), ("/v1/admin/risk-rulesets", S.PREMIUM_URL),
    ("/v1/payments", S.PAYMENT_URL), ("/v1/admin/refunds", S.PAYMENT_URL), ("/v1/admin/payouts", S.PAYMENT_URL),
    ("/v1/admin/reconciliation", S.PAYMENT_URL), ("/v1/admin/payments", S.PAYMENT_URL),
    ("/v1/claims", S.CLAIMS_URL), ("/v1/admin/claims", S.CLAIMS_URL),
    ("/v1/notifications", S.NOTIFICATION_URL), ("/v1/admin/notification-templates", S.NOTIFICATION_URL), ("/v1/admin/notifications", S.NOTIFICATION_URL),
    ("/v1/documents", S.DOCUMENT_URL), ("/v1/admin/documents", S.DOCUMENT_URL), ("/v1/admin/document-templates", S.DOCUMENT_URL),
    ("/v1/rag", S.RAG_URL), ("/v1/admin/rag", S.RAG_URL),
    ("/v1/admin/dashboard", S.ADMIN_URL), ("/v1/admin/approvals", S.ADMIN_URL), ("/v1/admin/staff", S.ADMIN_URL),
    ("/v1/admin/feature-flags", S.ADMIN_URL), ("/v1/admin/settings", S.ADMIN_URL),
    ("/v1/admin/audit", S.AUDIT_URL),
    ("/v1/admin/analytics", S.ANALYTICS_URL), ("/v1/admin/reports", S.ANALYTICS_URL),
    ("/v1/assistant", S.ASSISTANT_URL), ("/v1/admin/assistant", S.ASSISTANT_URL),
], key=lambda r: -len(r[0]))
PUBLIC = ("/v1/auth/register", "/v1/auth/login", "/v1/auth/refresh", "/v1/auth/entra/exchange", "/v1/auth/mfa/verify", "/v1/auth/password/", "/v1/auth/verify-email",
          "/.well-known/", "/v1/products", "/v1/payments/webhooks/")
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length"}
# SECURITY: the shared proxy client must never keep cookies — otherwise one user's Set-Cookie (refresh token) would be
# replayed on other users' requests. A cookie policy with no allowed domains makes the jar permanently empty.
_NO_COOKIES = CookieJar(policy=DefaultCookiePolicy(allowed_domains=[]))
client = httpx.AsyncClient(timeout=httpx.Timeout(settings.UPSTREAM_TIMEOUT_S, connect=3), limits=httpx.Limits(max_connections=200),
                           cookies=_NO_COOKIES)
verifier = JwtVerifier(settings.JWKS_URL, settings.JWT_ISSUER, settings.JWT_AUDIENCE)
_breaker: dict[str, dict[str, float]] = {}


def upstream_for(path: str) -> str | None:
    # policies routes live in policy-service except the premium schedule (payment-service)
    if path.startswith("/v1/policies/") and path.endswith("/premium-schedule"):
        return S.PAYMENT_URL
    if path.startswith("/v1/policies"):
        return S.POLICY_URL
    return next((u for p, u in ROUTES if path == p or path.startswith(p + "/") or path.startswith(p + "?")), None)


async def rate_limit(request: Request, key: str, limit: int) -> dict[str, str]:
    r = request.app.state.rt.redis
    window = int(time.time() // 60)
    k = f"rl:{key}:{window}"
    n = await r.incr(k)
    if n == 1:
        await r.expire(k, 70)
    headers = {"RateLimit-Limit": str(limit), "RateLimit-Remaining": str(max(limit - n, 0)), "RateLimit-Reset": str(60 - int(time.time() % 60))}
    if n > limit:
        raise ApiError(429, "RATE_LIMITED", "Too many requests", "Slow down and retry shortly")
    return headers


router = APIRouter()


@router.get("/v1/gateway/routes", tags=["Gateway"])
async def routes(_: CurrentUser = Depends(require_roles("ADMIN", "SUPER_ADMIN"))) -> list[dict]:
    return [{"prefix": p, "upstream": u, "auth": not any(p.startswith(x.rstrip("/")) for x in PUBLIC)} for p, u in ROUTES]


@router.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
async def proxy(path: str, request: Request):
    full = "/" + path
    if full.startswith("/v1/internal") or "/internal/" in full:
        raise ApiError(404, "NOT_FOUND", "Not found")
    upstream = upstream_for(full)
    if upstream is None:
        raise ApiError(404, "NOT_FOUND", "No route for this path")
    limit_mb = settings.MAX_UPLOAD_MB if full.startswith("/v1/documents") else settings.MAX_BODY_MB
    if int(request.headers.get("content-length") or 0) > limit_mb * 1024 * 1024:
        raise ApiError(413, "PAYLOAD_TOO_LARGE", f"Request body exceeds {limit_mb} MB")
    ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "unknown").split(",")[0].strip()
    public = any(full.startswith(p) for p in PUBLIC)
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        claims = await verifier.verify(auth[7:])
        rl = await rate_limit(request, f"user:{claims['sub']}", settings.RATE_LIMIT_USER_RPM)
    elif public:
        rl = await rate_limit(request, f"ip:{hashlib.sha256(ip.encode()).hexdigest()[:16]}", settings.RATE_LIMIT_ANON_RPM)
    else:
        raise ApiError(401, "AUTH_TOKEN_MISSING", "Authentication required")
    br = _breaker.setdefault(upstream, {"fails": 0, "open_until": 0})
    if br["open_until"] > time.time():
        raise ApiError(503, "UPSTREAM_UNAVAILABLE", "Service temporarily unavailable (circuit open)")
    headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP}
    headers["x-correlation-id"] = request.state.correlation_id
    headers["x-forwarded-for"] = ip
    url = upstream + full + (f"?{request.url.query}" if request.url.query else "")
    req = client.build_request(request.method, url, headers=headers, content=request.stream())
    try:
        resp = await client.send(req, stream=True)
        br["fails"] = 0
    except httpx.HTTPError as exc:
        br["fails"] += 1
        if br["fails"] >= 5:
            br["open_until"] = time.time() + 30
        raise ApiError(503 if not isinstance(exc, httpx.TimeoutException) else 504,
                       "UPSTREAM_UNAVAILABLE" if not isinstance(exc, httpx.TimeoutException) else "UPSTREAM_TIMEOUT", "Upstream unavailable") from exc
    if resp.status_code >= 500:
        br["fails"] += 1
        if br["fails"] >= 5:
            br["open_until"] = time.time() + 30
    out_headers: list[tuple[str, str]] = [(k, v) for k, v in resp.headers.multi_items() if k.lower() not in HOP | {"content-encoding"}]  # body is decoded below
    out_headers += list(rl.items())
    r = StreamingResponse(resp.aiter_bytes(), status_code=resp.status_code, background=BackgroundTask(resp.aclose))
    r.raw_headers = [(k.lower().encode(), v.encode()) for k, v in out_headers]
    return r


app = create_service_app(settings, title="API Gateway", routers=[router], use_db=False)

