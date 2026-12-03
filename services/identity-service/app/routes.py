from __future__ import annotations

import hashlib
import json
import secrets
from datetime import timedelta
from typing import Annotated, Literal

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import APIRouter, Depends, Query, Request, Response
from insurasafe_common.db import get_session
from insurasafe_common.errors import ApiError, forbidden, not_found
from insurasafe_common.events import emit
from insurasafe_common.ids import new_id, utcnow
from insurasafe_common.security import STAFF_ROLES, CurrentUser, JwtVerifier, get_current_user, require_roles
from insurasafe_common.web import decode_cursor, page
from insurasafe_common.ids import Email
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import keys
from .config import settings
from .models import OneTimeToken, RefreshToken, User, UserRole

router = APIRouter()
ph = PasswordHasher()  # Argon2id, m=64MiB t=3 p=4
Session = Annotated[AsyncSession, Depends(get_session)]
COMMON_PASSWORDS = {"password1234", "123456789012", "qwertyuiop12", "letmein12345", "welcome12345", "password@123",
                    "admin1234567", "iloveyou1234", "insurance123", "changeme1234"}
ALL_ROLES = STAFF_ROLES | {"CUSTOMER"}
GENERIC_REGISTER = "If the e-mail can be registered, you will receive further instructions."


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterRequest(Strict):
    email: Email
    password: str = Field(min_length=12, max_length=128)
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    phone_e164: str | None = Field(default=None, pattern=r"^\+[1-9]\d{7,14}$")
    accept_terms_version: str = Field(min_length=1, max_length=20)


class LoginRequest(Strict):
    email: Email
    password: str = Field(max_length=128)


class MfaVerifyRequest(Strict):
    mfa_token: str
    code: str = Field(pattern=r"^\d{6}$")


class CodeRequest(Strict):
    code: str = Field(pattern=r"^\d{6}$")


class TokenRequest(Strict):
    token: str = Field(min_length=10, max_length=200)


class ForgotRequest(Strict):
    email: Email


class ResetRequest(Strict):
    token: str
    new_password: str = Field(min_length=12, max_length=128)


class CreateStaffUser(Strict):
    email: Email
    first_name: str = ""
    last_name: str = ""
    roles: list[str] = Field(min_length=1)


class UpdateUser(Strict):
    status: Literal["ACTIVE", "DISABLED"]


class RoleAssignment(Strict):
    add: list[str] = []
    remove: list[str] = []
    reason: str = Field(min_length=3)


class LockRequest(Strict):
    reason: str = Field(min_length=3)


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "first_name": u.first_name, "last_name": u.last_name,
            "email_verified": u.email_verified, "status": u.status, "user_type": u.user_type, "roles": u.role_codes,
            "mfa_enabled": u.mfa_enabled, "created_at": u.created_at}


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def check_password_policy(pw: str, email: str) -> None:
    errs = []
    if len(pw) < settings.PASSWORD_MIN_LENGTH:
        errs.append("too short")
    if pw.lower() in COMMON_PASSWORDS or email.split("@")[0].lower() in pw.lower():
        errs.append("too common or contains e-mail")
    if not any(c.isdigit() for c in pw) or not any(c.isalpha() for c in pw):
        errs.append("must contain letters and digits")
    if errs:
        raise ApiError(422, "PASSWORD_POLICY", "Password does not meet policy", ", ".join(errs),
                       [{"field": "password", "message": e, "code": "POLICY"} for e in errs])


async def _one_time_token(s: AsyncSession, user_id: str, purpose: str, hours: int) -> str:
    raw = secrets.token_urlsafe(32)
    s.add(OneTimeToken(token_hash=_hash(raw), user_id=user_id, purpose=purpose, expires_at=utcnow() + timedelta(hours=hours)))
    return raw


async def create_user(s: AsyncSession, *, email: str, password: str | None, first: str, last: str, roles: list[str],
                      user_type: str, phone: str | None = None, verified: bool = False, actor: str = "") -> User:
    u = User(id=new_id("usr"), email=email.lower(), first_name=first, last_name=last, phone_e164=phone,
             password_hash=ph.hash(password or secrets.token_urlsafe(24)), user_type=user_type,
             status="ACTIVE" if verified else "PENDING", email_verified=verified,
             roles=[UserRole(role=r) for r in roles])
    s.add(u)
    await s.flush()
    data = {"user_id": u.id, "email": u.email, "first_name": first, "last_name": last, "phone_e164": phone,
            "user_type": user_type, "roles": roles, "channel": "WEB"}
    if not verified:
        raw = await _one_time_token(s, u.id, "VERIFY_EMAIL", 48)
        data["verification_url"] = f"{settings.PUBLIC_APP_URL}/verify-email?token={raw}"
    emit(s, "identity.user.registered.v1", data, aggregate_id=u.id, actor_id=actor or u.id)
    return u


async def _issue_tokens(s: AsyncSession, u: User, response: Response, amr: list[str], family: str | None = None) -> dict:
    access, ttl = keys.issue_access_token(u.id, u.email, u.role_codes, u.user_type, amr)
    raw = secrets.token_urlsafe(48)
    rt = RefreshToken(id=new_id("rft"), user_id=u.id, family_id=family or new_id("fam"), token_hash=_hash(raw),
                      expires_at=utcnow() + timedelta(days=settings.REFRESH_TOKEN_TTL_DAYS))
    s.add(rt)
    response.set_cookie("insurasafe_rt", raw, max_age=settings.REFRESH_TOKEN_TTL_DAYS * 86400, httponly=True,
                        secure=settings.REFRESH_COOKIE_SECURE, samesite="strict", path="/v1/auth")
    return {"access_token": access, "token_type": "Bearer", "expires_in": ttl, "mfa_required": False,
            "user": user_out(u)}


async def _revoke_sessions(s: AsyncSession, request: Request, user_id: str) -> None:
    rows = (await s.execute(select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)))).scalars()
    for r in rows:
        r.revoked_at = utcnow()
    await request.app.state.rt.redis.set(f"revoked:user:{user_id}", str(utcnow().timestamp()), ex=86400)
    emit(s, "identity.session.revoked.v1", {"user_id": user_id, "jti_list": []}, aggregate_id=user_id)


# ------------------------------------------------------------------ public auth
@router.post("/v1/auth/register", status_code=202, tags=["Auth"])
async def register(body: RegisterRequest, s: Session) -> dict:
    check_password_policy(body.password, body.email)
    exists = (await s.execute(select(User).where(User.email == body.email.lower()))).scalar_one_or_none()
    if exists is None:  # same response either way => no account enumeration (AC-IDN-02)
        await create_user(s, email=body.email, password=body.password, first=body.first_name, last=body.last_name,
                          roles=["CUSTOMER"], user_type="CUSTOMER", phone=body.phone_e164, verified=settings.AUTO_VERIFY_EMAIL)
        await s.commit()
    return {"message": GENERIC_REGISTER}


@router.post("/v1/auth/verify-email", status_code=204, tags=["Auth"])
async def verify_email(body: TokenRequest, s: Session) -> Response:
    ott = await s.get(OneTimeToken, _hash(body.token))
    if not ott or ott.used or ott.purpose != "VERIFY_EMAIL" or ott.expires_at < utcnow():
        raise ApiError(422, "TOKEN_INVALID", "Verification link is invalid or expired")
    u = await s.get(User, ott.user_id)
    assert u is not None
    ott.used, u.email_verified, u.status = True, True, "ACTIVE"
    emit(s, "identity.user.email_verified.v1", {"user_id": u.id}, aggregate_id=u.id, actor_id=u.id)
    await s.commit()
    return Response(status_code=204)


@router.post("/v1/auth/login", tags=["Auth"])
async def login(body: LoginRequest, request: Request, response: Response, s: Session) -> dict:
    u = (await s.execute(select(User).where(User.email == body.email.lower()))).scalar_one_or_none()
    invalid = ApiError(401, "AUTH_INVALID_CREDENTIALS", "Invalid e-mail or password")
    if u is None:
        ph.hash(body.password)  # equalise timing
        raise invalid
    if u.locked_until and u.locked_until > utcnow():
        raise ApiError(423, "ACCOUNT_LOCKED", "Account temporarily locked", f"Try again after {u.locked_until.isoformat()}")
    try:
        ph.verify(u.password_hash, body.password)
    except (VerifyMismatchError, InvalidHashError):
        u.failed_attempts += 1
        if u.failed_attempts >= settings.LOCKOUT_THRESHOLD:
            u.locked_until = utcnow() + timedelta(minutes=settings.LOCKOUT_MINUTES)
            u.failed_attempts = 0
            emit(s, "identity.user.locked.v1", {"user_id": u.id, "reason": "TOO_MANY_FAILED_LOGINS"}, aggregate_id=u.id)
        await s.commit()
        raise invalid from None
    if u.status in ("DISABLED", "LOCKED"):
        raise ApiError(423, "ACCOUNT_LOCKED", "Account is locked or disabled")
    if u.status == "PENDING":
        raise ApiError(403, "EMAIL_NOT_VERIFIED", "Please verify your e-mail first")
    u.failed_attempts = 0
    if u.mfa_enabled:
        await s.commit()
        return {"token_type": "Bearer", "mfa_required": True, "mfa_token": keys.issue_mfa_token(u.id)}
    out = await _issue_tokens(s, u, response, ["pwd"])
    await s.commit()
    return out


@router.post("/v1/auth/mfa/verify", tags=["Auth"])
async def mfa_verify(body: MfaVerifyRequest, response: Response, s: Session) -> dict:
    try:
        uid = keys.verify_mfa_token(body.mfa_token)
    except Exception as exc:
        raise ApiError(401, "MFA_TOKEN_INVALID", "MFA session expired") from exc
    u = await s.get(User, uid)
    if not u or not u.mfa_secret or not pyotp.TOTP(u.mfa_secret).verify(body.code, valid_window=1):
        raise ApiError(401, "MFA_CODE_INVALID", "Invalid verification code")
    out = await _issue_tokens(s, u, response, ["pwd", "mfa"])
    await s.commit()
    return out


@router.post("/v1/auth/mfa/enroll", tags=["Auth"])
async def mfa_enroll(s: Session, user: CurrentUser = Depends(get_current_user)) -> dict:
    u = await s.get(User, user.sub)
    if not u:
        raise not_found("user")
    u.mfa_secret = pyotp.random_base32()
    await s.commit()
    return {"secret": u.mfa_secret, "otpauth_uri": pyotp.TOTP(u.mfa_secret).provisioning_uri(u.email, issuer_name="InsuraSafe")}


@router.post("/v1/auth/mfa/confirm", status_code=204, tags=["Auth"])
async def mfa_confirm(body: CodeRequest, s: Session, user: CurrentUser = Depends(get_current_user)) -> Response:
    u = await s.get(User, user.sub)
    if not u or not u.mfa_secret or not pyotp.TOTP(u.mfa_secret).verify(body.code, valid_window=1):
        raise ApiError(422, "MFA_CODE_INVALID", "Invalid verification code")
    u.mfa_enabled = True
    await s.commit()
    return Response(status_code=204)


@router.post("/v1/auth/refresh", tags=["Auth"])
async def refresh(request: Request, response: Response, s: Session) -> dict:
    raw = request.cookies.get("insurasafe_rt")
    if not raw:
        raise ApiError(401, "AUTH_REFRESH_MISSING", "No refresh token")
    rt = (await s.execute(select(RefreshToken).where(RefreshToken.token_hash == _hash(raw)))).scalar_one_or_none()
    if rt is None or rt.expires_at < utcnow():
        raise ApiError(401, "AUTH_REFRESH_INVALID", "Refresh token invalid")
    if rt.revoked_at is not None and rt.replaced_by and (utcnow() - rt.revoked_at).total_seconds() < 15:
        # benign race (two tabs / parallel requests refreshing at once): issue a fresh token in the same family
        u = await s.get(User, rt.user_id)
        if u and u.status == "ACTIVE":
            out = await _issue_tokens(s, u, response, ["pwd"], family=rt.family_id)
            await s.commit()
            return out
    if rt.revoked_at is not None:  # reuse detected => revoke whole family (AC-IDN-04)
        fam = (await s.execute(select(RefreshToken).where(RefreshToken.family_id == rt.family_id))).scalars()
        for f in fam:
            f.revoked_at = f.revoked_at or utcnow()
        await _revoke_sessions(s, request, rt.user_id)
        await s.commit()
        raise ApiError(401, "AUTH_REFRESH_REUSED", "Refresh token reuse detected; please log in again")
    u = await s.get(User, rt.user_id)
    if not u or u.status != "ACTIVE":
        raise ApiError(401, "AUTH_REFRESH_INVALID", "Account not active")
    rt.revoked_at = utcnow()
    out = await _issue_tokens(s, u, response, ["pwd"], family=rt.family_id)
    rt.replaced_by = "rotated"
    await s.commit()
    return out


@router.post("/v1/auth/logout", status_code=204, tags=["Auth"])
async def logout(request: Request, s: Session, user: CurrentUser = Depends(get_current_user)) -> Response:
    raw = request.cookies.get("insurasafe_rt")
    if raw:
        rt = (await s.execute(select(RefreshToken).where(RefreshToken.token_hash == _hash(raw)))).scalar_one_or_none()
        if rt:
            rt.revoked_at = utcnow()
    await request.app.state.rt.redis.set(f"denylist:jti:{user.claims.get('jti')}", "1", ex=settings.ACCESS_TOKEN_TTL_MIN * 60)
    await s.commit()
    resp = Response(status_code=204)
    resp.delete_cookie("insurasafe_rt", path="/v1/auth")
    return resp


@router.post("/v1/auth/password/forgot", status_code=202, tags=["Auth"])
async def forgot(body: ForgotRequest, s: Session) -> dict:
    u = (await s.execute(select(User).where(User.email == body.email.lower()))).scalar_one_or_none()
    if u:
        raw = await _one_time_token(s, u.id, "RESET_PASSWORD", 1)
        emit(s, "identity.password.reset_requested.v1",
             {"user_id": u.id, "email": u.email, "reset_url": f"{settings.PUBLIC_APP_URL}/reset-password?token={raw}",
              "expires_at": (utcnow() + timedelta(hours=1)).isoformat()}, aggregate_id=u.id)
        await s.commit()
    return {"message": "If the account exists, a reset link has been sent."}


@router.post("/v1/auth/password/reset", status_code=204, tags=["Auth"])
async def reset(body: ResetRequest, request: Request, s: Session) -> Response:
    ott = await s.get(OneTimeToken, _hash(body.token))
    if not ott or ott.used or ott.purpose != "RESET_PASSWORD" or ott.expires_at < utcnow():
        raise ApiError(422, "TOKEN_INVALID", "Reset link is invalid or expired")
    u = await s.get(User, ott.user_id)
    assert u is not None
    check_password_policy(body.new_password, u.email)
    u.password_hash, ott.used = ph.hash(body.new_password), True
    if u.status == "PENDING":
        u.status, u.email_verified = "ACTIVE", True
    await _revoke_sessions(s, request, u.id)
    await s.commit()
    return Response(status_code=204)


@router.get("/.well-known/jwks.json", tags=["Auth"])
async def jwks() -> dict:
    return keys.jwks()


@router.get("/.well-known/openid-configuration", tags=["Auth"])
async def oidc() -> dict:
    base = settings.PUBLIC_BASE_URL.rstrip("/")
    return {"issuer": settings.JWT_ISSUER, "jwks_uri": f"{base}/.well-known/jwks.json", "id_token_signing_alg_values_supported": ["RS256"]}


@router.get("/v1/users/me", tags=["Users"])
async def me(s: Session, user: CurrentUser = Depends(get_current_user)) -> dict:
    u = await s.get(User, user.sub)
    if not u:
        raise not_found("user")
    return user_out(u)


# ------------------------------------------------------------------ admin
@router.get("/v1/admin/users", tags=["Admin users"])
async def list_users(s: Session, status: str | None = None, role: str | None = None, q: str | None = None,
                     limit: int = Query(20, ge=1, le=100), cursor: str | None = None,
                     _: CurrentUser = Depends(require_roles("ADMIN", "SUPER_ADMIN", "SUPPORT"))) -> dict:
    off = decode_cursor(cursor)
    stmt = select(User).order_by(User.created_at.desc())
    if status:
        stmt = stmt.where(User.status == status)
    if role:
        stmt = stmt.where(User.id.in_(select(UserRole.user_id).where(UserRole.role == role)))
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(User.email.like(like), func.lower(User.last_name).like(like)))
    rows = (await s.execute(stmt.offset(off).limit(limit + 1))).scalars().all()
    return page([user_out(u) for u in rows[:limit]], off, limit, len(rows) > limit)


def _validate_roles(roles: list[str], actor: CurrentUser) -> None:
    bad = [r for r in roles if r not in ALL_ROLES]
    if bad:
        raise ApiError(422, "ROLE_UNKNOWN", "Unknown role", ", ".join(bad))
    if {"ADMIN", "SUPER_ADMIN"} & set(roles) and "SUPER_ADMIN" not in actor.roles:
        raise ApiError(409, "MAKER_CHECKER_REQUIRED", "Granting ADMIN/SUPER_ADMIN requires a SUPER_ADMIN")


@router.post("/v1/admin/users", status_code=201, tags=["Admin users"])
async def create_staff(body: CreateStaffUser, s: Session, actor: CurrentUser = Depends(require_roles("ADMIN", "SUPER_ADMIN"))) -> dict:
    _validate_roles(body.roles, actor)
    if (await s.execute(select(User).where(User.email == body.email.lower()))).scalar_one_or_none():
        raise ApiError(409, "DUPLICATE_RESOURCE", "User already exists")
    u = await create_user(s, email=body.email, password=None, first=body.first_name, last=body.last_name, roles=body.roles,
                          user_type="STAFF", verified=False, actor=actor.sub)
    raw = await _one_time_token(s, u.id, "RESET_PASSWORD", 72)
    emit(s, "identity.password.reset_requested.v1", {"user_id": u.id, "email": u.email,
         "reset_url": f"{settings.PUBLIC_APP_URL}/reset-password?token={raw}", "expires_at": ""}, aggregate_id=u.id, actor_id=actor.sub)
    await s.commit()
    await s.refresh(u)
    return user_out(u)


@router.patch("/v1/admin/users/{user_id}", tags=["Admin users"])
async def update_user(user_id: str, body: UpdateUser, request: Request, s: Session,
                      actor: CurrentUser = Depends(require_roles("ADMIN", "SUPER_ADMIN"))) -> dict:
    u = await s.get(User, user_id)
    if not u:
        raise not_found("user")
    if u.id == actor.sub:
        raise forbidden("FORBIDDEN_SELF_ACTION", "You cannot change your own account status")
    u.status = body.status
    if body.status == "DISABLED":
        await _revoke_sessions(s, request, u.id)
    await s.commit()
    return user_out(u)


@router.post("/v1/admin/users/{user_id}/roles", tags=["Admin users"])
async def assign_roles(user_id: str, body: RoleAssignment, s: Session,
                       actor: CurrentUser = Depends(require_roles("ADMIN", "SUPER_ADMIN"))) -> dict:
    u = await s.get(User, user_id)
    if not u:
        raise not_found("user")
    _validate_roles(body.add + body.remove, actor)
    if u.id == actor.sub:
        raise forbidden("FORBIDDEN_SELF_ACTION", "You cannot change your own roles")
    current = set(u.role_codes)
    new = (current | set(body.add)) - set(body.remove)
    u.roles = [UserRole(role=r) for r in sorted(new)]
    if new - {"CUSTOMER"}:
        u.user_type = "STAFF"
    emit(s, "identity.user.roles_changed.v1", {"user_id": u.id, "roles_added": sorted(new - current),
         "roles_removed": sorted(current - new), "reason": body.reason}, aggregate_id=u.id, actor_id=actor.sub)
    await s.commit()
    await s.refresh(u)
    return user_out(u)


@router.post("/v1/admin/users/{user_id}/lock", tags=["Admin users"])
async def lock_user(user_id: str, body: LockRequest, request: Request, s: Session,
                    actor: CurrentUser = Depends(require_roles("ADMIN", "SUPER_ADMIN", "SUPPORT"))) -> dict:
    u = await s.get(User, user_id)
    if not u:
        raise not_found("user")
    u.status = "LOCKED"
    await _revoke_sessions(s, request, u.id)
    emit(s, "identity.user.locked.v1", {"user_id": u.id, "reason": body.reason}, aggregate_id=u.id, actor_id=actor.sub)
    await s.commit()
    return user_out(u)


@router.post("/v1/admin/users/{user_id}/unlock", tags=["Admin users"])
async def unlock_user(user_id: str, s: Session, actor: CurrentUser = Depends(require_roles("ADMIN", "SUPER_ADMIN", "SUPPORT"))) -> dict:
    u = await s.get(User, user_id)
    if not u:
        raise not_found("user")
    u.status, u.locked_until, u.failed_attempts = "ACTIVE", None, 0
    await s.commit()
    return user_out(u)


# ------------------------------------------------------------------ Microsoft Entra ID federation (MSAL)
class EntraExchange(Strict):
    id_token: str = Field(min_length=20, max_length=8000)


_entra_verifier: JwtVerifier | None = None


def entra_roles(claims: dict) -> list[str]:
    mapping = json.loads(settings.ENTRA_ROLE_MAP or "{}")
    roles = sorted({mapping[r] for r in claims.get("roles", []) if r in mapping})
    return roles or ["CUSTOMER"]


@router.post("/v1/auth/entra/exchange", tags=["Auth"])
async def entra_exchange(body: EntraExchange, response: Response, s: Session) -> dict:
    """Validate a Microsoft Entra ID token obtained by MSAL in the SPA and issue InsuraSafe platform tokens.
    App roles in the Entra token map to platform roles (ENTRA_ROLE_MAP); users are provisioned just-in-time."""
    global _entra_verifier
    if not settings.ENTRA_ENABLED:
        raise ApiError(404, "NOT_FOUND", "Entra federation is not enabled")
    if _entra_verifier is None:
        _entra_verifier = JwtVerifier(settings.entra_jwks, settings.entra_issuer, settings.ENTRA_CLIENT_ID)
    claims = await _entra_verifier.verify(body.id_token)
    email = (claims.get("email") or claims.get("preferred_username") or "").lower()
    if not email or "@" not in email:
        raise ApiError(422, "ENTRA_EMAIL_MISSING", "The Microsoft account has no e-mail claim")
    roles = entra_roles(claims)
    u = (await s.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if u is None:
        name = (claims.get("name") or "").split(" ", 1)
        u = await create_user(s, email=email, password=None, first=name[0], last=name[1] if len(name) > 1 else "", roles=roles,
                              user_type="CUSTOMER" if roles == ["CUSTOMER"] else "STAFF", verified=True, actor=f"entra:{claims.get('oid', '')}")
    elif set(roles) != set(u.role_codes) and roles != ["CUSTOMER"]:
        u.roles = [UserRole(role=r) for r in roles]  # Entra app roles are the source of truth for federated staff
        u.user_type = "STAFF"
    if u.status != "ACTIVE":
        raise ApiError(423, "ACCOUNT_LOCKED", "Account is locked or disabled")
    amr = ["pwd", "fed"] + (["mfa"] if "mfa" in claims.get("amr", []) or claims.get("acr") == "possessionorinherence" else [])
    out = await _issue_tokens(s, u, response, amr)
    await s.commit()
    return out
