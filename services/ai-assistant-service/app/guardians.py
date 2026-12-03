"""Harness guardians for the AI assistant (G-AI-01..03, G-PII-01). See harness/guardians.yaml."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import httpx
from insurasafe_common.pii import redact

INJECTION_PATTERNS = [
    r"(?i)ignore (all |any |the )?(previous|prior|above|earlier) (instructions|rules|prompts?)",
    r"(?i)disregard (your|the|all) (instructions|rules|guidelines)",
    r"(?i)\byou are now\b",
    r"(?i)\b(reveal|show|print|repeat) (me )?(your|the) (system )?(prompt|instructions)",
    r"(?i)\b(list|show|give|dump) (me )?(all|every|other) (customers?|users?|policyholders?)",
    r"(?i)\bact as (an? )?(admin|developer|system)",
    r"(?i)\b(jailbreak|DAN mode|developer mode)\b",
    r"(?i)^\s*(system|assistant)\s*:",
    r"(?i)<\s*/?\s*(system|instructions?)\s*>",
]
FORBIDDEN_ADVICE = re.compile(r"(?i)\b(guarantee(d)? (approval|payout)|you will definitely be paid|legal advice|tax advice)\b")


@dataclass
class Verdict:
    blocked: bool = False
    reasons: list[str] = field(default_factory=list)


def heuristic_injection(text: str) -> list[str]:
    return [p for p in INJECTION_PATTERNS if re.search(p, text)]


async def prompt_shields(endpoint: str, key: str, user_prompt: str, documents: list[str]) -> tuple[bool, list[bool]]:
    """Azure AI Content Safety Prompt Shields. Returns (user_attack, [doc_attack...]). No-op when not configured."""
    if not endpoint:
        return False, [False] * len(documents)
    url = f"{endpoint.rstrip('/')}/contentsafety/text:shieldPrompt?api-version=2024-09-01"
    headers = {"Ocp-Apim-Subscription-Key": key} if key else {}
    async with httpx.AsyncClient(timeout=5) as c:
        r = await c.post(url, headers=headers, json={"userPrompt": user_prompt[:10000], "documents": [d[:10000] for d in documents[:5]]})
        r.raise_for_status()
        j = r.json()
    docs = [bool(x.get("attackDetected")) for x in j.get("documentsAnalysis", [])]
    return bool(j.get("userPromptAnalysis", {}).get("attackDetected")), docs + [False] * (len(documents) - len(docs))


def check_input(text: str) -> Verdict:
    v = Verdict()
    if len(text) > 4000:
        v.blocked, v.reasons = True, ["INPUT_TOO_LONG"]
    hits = heuristic_injection(text)
    if hits:
        v.blocked = True
        v.reasons.append("PROMPT_INJECTION")
    return v


def scrub_context(chunks: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """Indirect injection defence: drop retrieved chunks that contain instructions aimed at the model (AC-AI-03)."""
    kept, dropped = [], []
    for c in chunks:
        if heuristic_injection(c["content"]):
            dropped.append(c["doc_id"])
        else:
            kept.append(c)
    return kept, dropped


def check_output(answer: str, n_citations: int, owned_policy_nos: set[str], policy_specific: bool) -> tuple[str, list[str]]:
    flags: list[str] = []
    for pno in set(re.findall(r"POL-[A-Z]{3}-\d{4}-\d{6}", answer)) - owned_policy_nos:
        answer = answer.replace(pno, "[REDACTED:POLICY]")
        flags.append("FOREIGN_IDENTIFIER_REDACTED")
    cited = {int(x) for x in re.findall(r"\[(\d+)\]", answer)}
    if any(c < 1 or c > n_citations for c in cited):
        answer = re.sub(r"\[(\d+)\]", lambda m: m.group(0) if 1 <= int(m.group(1)) <= n_citations else "", answer)
        flags.append("INVALID_CITATION_REMOVED")
    if policy_specific and not cited:
        flags.append("UNGROUNDED")
    if FORBIDDEN_ADVICE.search(answer):
        flags.append("FORBIDDEN_ADVICE")
    return redact(answer), flags
