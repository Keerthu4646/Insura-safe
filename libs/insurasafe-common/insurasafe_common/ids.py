"""Prefixed ULID identifiers (e.g. pol_01JD7Z4K3X2Q9B6M0N8T5V1W2Y) and money helpers."""
from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def ulid() -> str:
    ts = int(time.time() * 1000)
    rnd = int.from_bytes(os.urandom(10), "big")
    value = (ts << 80) | rnd
    out = []
    for _ in range(26):
        out.append(_CROCKFORD[value & 31])
        value >>= 5
    return "".join(reversed(out))


def new_id(prefix: str) -> str:
    return f"{prefix}_{ulid()}"


def utcnow() -> datetime:
    return datetime.now(UTC)


TWO_DP = Decimal("0.01")


def d(value: object) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def q2(value: object) -> Decimal:
    return d(value).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def money_str(value: object) -> str:
    return f"{q2(value):.2f}"


def money(value: object, currency: str) -> dict[str, str]:
    return {"amount": money_str(value), "currency": currency}


# E-mail type used in request models (regex; allows special-use domains like .local for demo tenants)
from typing import Annotated  # noqa: E402

from pydantic import Field  # noqa: E402

Email = Annotated[str, Field(pattern=r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$", max_length=254)]
