"""PII / secret redaction (G-PII-01, G-SEC-01). Regex baseline; Presidio can be plugged in for NER in Azure."""
from __future__ import annotations

import re
from typing import Any

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("JWT", re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("SECRET", re.compile(r"(?i)(AccountKey|password|secret|sig)=([^;&\s]+)")),
    ("EMAIL_ADDRESS", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("CREDIT_CARD", re.compile(r"\b(?:\d[ -]?){13,16}\b")),
    ("IN_AADHAAR", re.compile(r"\b[2-9]\d{3}\s?\d{4}\s?\d{4}\b")),
    ("IN_PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("PHONE_NUMBER", re.compile(r"(?<![\w-])\+?\d[\d\s-]{8,13}\d\b")),
]

_KEEP = re.compile(r"(POL|CLM|RCP)-[A-Z0-9-]+")


def redact(text: str) -> str:
    if not text:
        return text
    keep: dict[str, str] = {}

    def _stash(m: re.Match[str]) -> str:
        key = f"\u0000{len(keep)}\u0000"
        keep[key] = m.group(0)
        return key

    out = _KEEP.sub(_stash, text)
    for name, pat in _PATTERNS:
        if name == "SECRET":
            out = pat.sub(lambda m: f"{m.group(1)}=[REDACTED:SECRET]", out)
        else:
            out = pat.sub(f"[REDACTED:{name}]", out)
    for k, v in keep.items():
        out = out.replace(k, v)
    return out


def redact_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, dict):
        return {k: ("[REDACTED]" if k.lower() in {"password", "token", "secret", "national_id", "id_number", "access_token"}
                    else redact_obj(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact_obj(v) for v in obj]
    return obj
