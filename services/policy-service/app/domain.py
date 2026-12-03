"""Pure domain logic: policy state machine and underwriting risk scoring (RR-01..12, domain-context §3)."""
from __future__ import annotations

from decimal import Decimal
from typing import Any

POLICY_TRANSITIONS = {
    "ACTIVE": {"GRACE", "LAPSED", "CANCELLED", "EXPIRED", "RENEWED"},
    "GRACE": {"ACTIVE", "LAPSED", "CANCELLED"},
    "LAPSED": {"ACTIVE"},  # reinstatement
    "EXPIRED": {"RENEWED"},
    "CANCELLED": set(),
    "RENEWED": set(),
}
PROPOSAL_TRANSITIONS = {
    "SUBMITTED": {"REFERRED", "AWAITING_PAYMENT", "DECLINED"},
    "REFERRED": {"AWAITING_PAYMENT", "DECLINED", "REFERRED"},
    "AWAITING_PAYMENT": {"ISSUED", "DECLINED", "EXPIRED"},
    "ISSUED": set(), "DECLINED": set(), "EXPIRED": set(),
}
LINE3 = {"MOTOR": "MOT", "HEALTH": "HLT", "LIFE": "LIF", "HOME": "HOM", "TRAVEL": "TRV", "PERSONAL_ACCIDENT": "PAC",
         "CYBER": "CYB", "PET": "PET", "GADGET": "GAD", "COMMERCIAL": "COM"}
# Auto-underwriting SI limits per line (RR-04) — proposed defaults, configurable
AUTO_SI_LIMIT = {"LIFE": Decimal(10_000_000), "HEALTH": Decimal(2_500_000), "MOTOR": Decimal(5_000_000), "HOME": Decimal(20_000_000),
                 "COMMERCIAL": Decimal(10_000_000)}
APPROVE_BELOW, DECLINE_FROM = 40, 70


class IllegalTransition(Exception):
    pass


def transition(table: dict[str, set[str]], current: str, new: str) -> None:
    if new not in table.get(current, set()):
        raise IllegalTransition(f"Cannot move from {current} to {new}")


def risk_score(line: str, product_code: str, si: Decimal, rd: dict[str, Any], *, duplicate_active: bool,
               declarations: dict[str, Any]) -> tuple[int, list[str], str | None]:
    """Returns (score, reasons, hard_outcome) where hard_outcome is REFER/DECLINE when a hard rule fires."""
    score, reasons, hard = 0, [], None
    age = rd.get("age") or rd.get("eldest_age")
    if age is not None:
        a = int(age)
        if line in ("HEALTH", "LIFE") and a > 50 and product_code != "HLT-SNR":
            score += 10 if a <= 55 else 20
            reasons.append(f"RR-01 age {a} outside core band")
        if product_code == "HLT-SNR" and a > 75:
            score += 20
            reasons.append(f"RR-01 age {a} high for senior product")
    ped = int(rd.get("pre_existing_conditions") or 0)
    if ped:
        score += min(15 * ped, 40)
        reasons.append(f"RR-02 {ped} pre-existing condition(s) declared")
    if declarations.get("health_disclosed") and line in ("HEALTH", "LIFE") and not ped:
        score += 15
        reasons.append("RR-02 health disclosure made")
    claims = int(rd.get("claims_last_year") or 0) + (1 if declarations.get("prior_claims_disclosed") else 0)
    if claims:
        score += min(10 * claims, 30)
        reasons.append(f"RR-03 {claims} prior claim(s)")
    if line in AUTO_SI_LIMIT and si > AUTO_SI_LIMIT[line]:
        score += 25
        reasons.append(f"RR-04 sum insured above auto-underwriting limit {AUTO_SI_LIMIT[line]}")
    if str(rd.get("occupation_class", "1")) == "3":
        score += 20
        reasons.append("RR-05 hazardous occupation class 3")
    if rd.get("zone") == "HIGH" or rd.get("fire_zone") == "HIGH":
        score += 10
        reasons.append("RR-06 high-risk location")
    bmi = rd.get("bmi")
    if bmi is not None and line in ("HEALTH", "LIFE") and not 18 <= float(bmi) <= 32:
        score += 15
        reasons.append(f"RR-08 BMI {bmi} outside 18-32")
    if rd.get("tobacco") is True and line in ("HEALTH", "LIFE"):
        score += 10
        reasons.append("RR-09 tobacco user")
    if line == "MOTOR" and int(rd.get("vehicle_age") or 0) > 10:
        score += 15
        reasons.append("RR-10 vehicle older than 10 years")
    if line == "LIFE" and rd.get("annual_income") and si > Decimal(str(rd["annual_income"])) * 25:
        score += 30
        reasons.append("Financial underwriting: sum assured above 25x income")
    if duplicate_active:
        hard = "REFER"
        reasons.append("RR-12 duplicate active policy for the same risk")
    return min(score, 100), reasons, hard


def decision_for(score: int, hard: str | None) -> str:
    if hard == "DECLINE" or score >= DECLINE_FROM:
        return "DECLINED"
    if hard == "REFER" or score >= APPROVE_BELOW:
        return "REFERRED"
    return "APPROVED"
