from __future__ import annotations

import logging

from insurasafe_common.app import Runtime, create_service_app
from insurasafe_common.db import get_database
from insurasafe_common.security import JwtVerifier
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from . import keys
from .config import settings
from .models import User
from .routes import create_user, router

log = logging.getLogger("identity-service")

DEMO_USERS = [
    ("admin@insurasafe.local", "Asha", "Admin", ["ADMIN", "SUPER_ADMIN"]),
    ("underwriter@insurasafe.local", "Uma", "Underwriter", ["UNDERWRITER"]),
    ("adjuster@insurasafe.local", "Arjun", "Adjuster", ["CLAIMS_ADJUSTER"]),
    ("claimsmanager@insurasafe.local", "Meera", "Manager", ["CLAIMS_MANAGER"]),
    ("pricing@insurasafe.local", "Pranav", "Pricing", ["PRICING_ANALYST"]),
    ("actuary@insurasafe.local", "Anil", "Actuary", ["ACTUARY"]),
    ("finance@insurasafe.local", "Farah", "Finance", ["FINANCE"]),
    ("analyst@insurasafe.local", "Nisha", "Analyst", ["ANALYST", "AI_OWNER"]),
    ("auditor@insurasafe.local", "Dev", "Auditor", ["AUDITOR", "COMPLIANCE"]),
    ("support@insurasafe.local", "Sara", "Support", ["SUPPORT"]),
    ("customer@insurasafe.local", "Ravi", "Kumar", ["CUSTOMER"]),
]


async def startup(rt: Runtime) -> None:
    async with get_database().sessionmaker() as s:
        await keys.load_or_create_keys(s)
        if settings.SEED_DEMO_USERS:
            for email, first, last, roles in DEMO_USERS:
                if (await s.execute(select(User).where(User.email == email))).scalar_one_or_none() is None:
                    await create_user(s, email=email, password=settings.SEED_PASSWORD, first=first, last=last, roles=roles,
                                      user_type="CUSTOMER" if roles == ["CUSTOMER"] else "STAFF", verified=True)
            await s.commit()


async def on_provision(s: AsyncSession, event: dict) -> None:
    """admin.user.provision_requested.v1 -> create staff user with reset link."""
    d = event["data"]
    if (await s.execute(select(User).where(User.email == d["email"].lower()))).scalar_one_or_none():
        return
    await create_user(s, email=d["email"], password=None, first=d.get("first_name", ""), last=d.get("last_name", ""),
                      roles=d["roles"], user_type="STAFF", verified=False, actor=event.get("actorid", ""))


app = create_service_app(
    settings, title="Identity Service", routers=[router], startup=[startup],
    handlers={"admin.user.provision_requested.v1": on_provision},
    verifier=JwtVerifier(settings.JWKS_URL, settings.JWT_ISSUER, settings.JWT_AUDIENCE, local_keys=keys.public_keys),
)
