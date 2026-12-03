"""RS256 signing keys: generated once, persisted, exposed via JWKS. In Azure the private key lives in Key Vault."""
from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from insurasafe_common.ids import new_id, ulid, utcnow
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .models import SigningKey

_active: dict[str, Any] = {}
_public: dict[str, Any] = {}
_jwks: list[dict[str, Any]] = []


async def load_or_create_keys(session: AsyncSession) -> None:
    rows = (await session.execute(select(SigningKey).where(SigningKey.status == "ACTIVE"))).scalars().all()
    if not rows:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
        kid = new_id("kid")
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
        jwk.update({"kid": kid, "use": "sig", "alg": "RS256"})
        row = SigningKey(kid=kid, private_pem=pem, public_jwk=jwk, status="ACTIVE", created_at=utcnow())
        session.add(row)
        await session.commit()
        rows = [row]
    _jwks.clear()
    for r in rows:
        priv = serialization.load_pem_private_key(r.private_pem.encode(), password=None)
        _active["kid"], _active["key"] = r.kid, priv
        _public[r.kid] = priv.public_key()
        _jwks.append(r.public_jwk)


def public_keys() -> dict[str, Any]:
    return _public


def jwks() -> dict[str, Any]:
    return {"keys": _jwks}


def issue_access_token(user_id: str, email: str, roles: list[str], user_type: str, amr: list[str]) -> tuple[str, int]:
    now = utcnow()
    ttl = settings.ACCESS_TOKEN_TTL_MIN * 60
    claims = {"iss": settings.JWT_ISSUER, "aud": settings.JWT_AUDIENCE, "sub": user_id, "email": email, "roles": roles,
              "utype": user_type, "amr": amr, "tid": settings.TENANT_ID, "iat": int(now.timestamp()),
              "exp": int((now + timedelta(seconds=ttl)).timestamp()), "jti": ulid()}
    return jwt.encode(claims, _active["key"], algorithm="RS256", headers={"kid": _active["kid"]}), ttl


def issue_mfa_token(user_id: str) -> str:
    now = utcnow()
    claims = {"iss": settings.JWT_ISSUER, "aud": "insurasafe-mfa", "sub": user_id, "iat": int(now.timestamp()),
              "exp": int((now + timedelta(minutes=5)).timestamp())}
    return jwt.encode(claims, _active["key"], algorithm="RS256", headers={"kid": _active["kid"]})


def verify_mfa_token(token: str) -> str:
    header = jwt.get_unverified_header(token)
    claims = jwt.decode(token, _public[header["kid"]], algorithms=["RS256"], audience="insurasafe-mfa",
                        issuer=settings.JWT_ISSUER)
    return claims["sub"]
