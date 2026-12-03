"""JWT verification (JWKS), current user, RBAC guards (G-AUTHZ-01)."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import httpx
import jwt
from fastapi import Depends, Request

from .errors import ApiError, forbidden

STAFF_ROLES = {
    "AGENT", "SUPPORT", "UNDERWRITER", "CLAIMS_ADJUSTER", "CLAIMS_MANAGER", "PRICING_ANALYST", "ACTUARY", "FINANCE",
    "ANALYST", "MARKETING", "COMPLIANCE", "AUDITOR", "AI_OWNER", "ADMIN", "SUPER_ADMIN",
}


@dataclass
class CurrentUser:
    sub: str
    roles: list[str]
    email: str = ""
    user_type: str = "CUSTOMER"
    amr: list[str] = field(default_factory=list)
    token: str = ""
    claims: dict[str, Any] = field(default_factory=dict)

    @property
    def is_staff(self) -> bool:
        return bool(STAFF_ROLES.intersection(self.roles))

    def has(self, *roles: str) -> bool:
        return bool(set(roles).intersection(self.roles))


class JwtVerifier:
    """Verifies RS256 tokens using the identity-service JWKS (cached 5 min) or a local key provider."""

    def __init__(self, jwks_url: str, issuer: str, audience: str, local_keys: Any = None) -> None:
        self.jwks_url, self.issuer, self.audience = jwks_url, issuer, audience
        self.local_keys = local_keys  # callable returning {kid: public_key} (identity-service)
        self._keys: dict[str, Any] = {}
        self._fetched = 0.0

    async def _key(self, kid: str) -> Any:
        if self.local_keys is not None:
            keys = self.local_keys()
            if kid in keys:
                return keys[kid]
        if kid not in self._keys or time.time() - self._fetched > 300:
            try:
                async with httpx.AsyncClient(timeout=3) as c:
                    r = await c.get(self.jwks_url)
                    r.raise_for_status()
                self._keys = {k["kid"]: jwt.algorithms.RSAAlgorithm.from_jwk(k) for k in r.json()["keys"]}
                self._fetched = time.time()
            except httpx.HTTPError as exc:
                raise ApiError(503, "UPSTREAM_UNAVAILABLE", "Identity keys unavailable", str(exc)) from exc
        if kid not in self._keys:
            raise ApiError(401, "AUTH_TOKEN_INVALID", "Unknown signing key")
        return self._keys[kid]

    async def verify(self, token: str) -> dict[str, Any]:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise ApiError(401, "AUTH_TOKEN_INVALID", "Malformed token") from exc
        if header.get("alg") != "RS256":
            raise ApiError(401, "AUTH_TOKEN_INVALID", "Unsupported algorithm")
        key = await self._key(header.get("kid", ""))
        try:
            return jwt.decode(token, key, algorithms=["RS256"], audience=self.audience, issuer=self.issuer)
        except jwt.ExpiredSignatureError as exc:
            raise ApiError(401, "AUTH_TOKEN_EXPIRED", "Token expired") from exc
        except jwt.PyJWTError as exc:
            raise ApiError(401, "AUTH_TOKEN_INVALID", "Invalid token") from exc


_verifier: JwtVerifier | None = None
_enforce_staff_mfa = False
_redis: Any = None


def configure_security(verifier: JwtVerifier, enforce_staff_mfa: bool, redis: Any = None) -> None:
    global _verifier, _enforce_staff_mfa, _redis
    _verifier, _enforce_staff_mfa, _redis = verifier, enforce_staff_mfa, redis


async def _user_from_request(request: Request) -> CurrentUser:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        raise ApiError(401, "AUTH_TOKEN_MISSING", "Authentication required")
    token = auth[7:].strip()
    assert _verifier is not None
    claims = await _verifier.verify(token)
    if _redis is not None:  # session revocation (identity.session.revoked / user.locked)
        revoked_at = await _redis.get(f"revoked:user:{claims['sub']}")
        if revoked_at and int(float(revoked_at)) > int(claims.get("iat", 0)):
            raise ApiError(401, "AUTH_SESSION_REVOKED", "Session revoked")
        if await _redis.exists(f"denylist:jti:{claims.get('jti', '')}"):
            raise ApiError(401, "AUTH_SESSION_REVOKED", "Session revoked")
    return CurrentUser(sub=claims["sub"], roles=list(claims.get("roles", [])), email=claims.get("email", ""),
                       user_type=claims.get("utype", "CUSTOMER"), amr=list(claims.get("amr", [])), token=token, claims=claims)


async def get_current_user(request: Request) -> CurrentUser:
    user = await _user_from_request(request)
    request.state.user = user
    return user


def require_roles(*roles: str):
    """Dependency: allow if user has any listed role. Special values: ANY (any authenticated), STAFF (any staff role)."""

    async def _dep(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        allowed = "ANY" in roles or bool(set(roles).intersection(user.roles)) or ("STAFF" in roles and user.is_staff)
        if not allowed:
            raise forbidden()
        if _enforce_staff_mfa and user.is_staff and "mfa" not in user.amr and "CUSTOMER" not in roles:
            raise ApiError(403, "MFA_REQUIRED", "Multi-factor authentication required for staff")
        return user

    return _dep


def owner_filter_applies(user: CurrentUser) -> bool:
    """Customers only see their own data; staff see all (subject to role)."""
    return not user.is_staff
