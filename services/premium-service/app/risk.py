"""Configurable underwriting risk-scoring engine (domain-context §3, RR-01..12). Pure functions, no I/O.

A risk ruleset is data (versioned, maker-checker published like premium rulesets):
{
  "bands": {"approve_below": 40, "decline_from": 70},
  "rules": [
    {"code": "RR-02", "description": "...", "lines": ["HEALTH","LIFE"], "products": [], "exclude_products": [],
     "when": {"field": "pre_existing_conditions", "op": "gte", "value": 1},
     "weight": 15, "per_unit_field": "pre_existing_conditions", "max_weight": 40, "outcome": null}
  ]
}
`outcome` = "REFER" | "DECLINE" makes a rule a hard rule (overrides the score band).
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

OPS = {"eq", "ne", "gt", "gte", "lt", "lte", "in", "not_in", "truthy", "falsy", "outside", "gt_field_times"}


class RiskRuleError(ValueError):
    pass


def _num(v: Any) -> Decimal:
    return v if isinstance(v, Decimal) else Decimal(str(v))


def _get(ctx: dict[str, Any], field: str) -> Any:
    cur: Any = ctx
    for part in field.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def matches(cond: dict[str, Any] | list[dict[str, Any]] | None, ctx: dict[str, Any]) -> bool:
    if cond is None:
        return True
    if isinstance(cond, list):  # all conditions must hold
        return all(matches(c, ctx) for c in cond)
    v = _get(ctx, cond["field"])
    op, target = cond.get("op", "eq"), cond.get("value")
    if op == "truthy":
        return bool(v) is True
    if op == "falsy":
        return not v
    if v is None:
        return False
    try:
        if op == "eq":
            return str(v).lower() == str(target).lower()
        if op == "ne":
            return str(v).lower() != str(target).lower()
        if op == "in":
            return str(v) in [str(x) for x in target]
        if op == "not_in":
            return str(v) not in [str(x) for x in target]
        if op == "outside":  # value outside [lo, hi]
            lo, hi = target
            return not (_num(lo) <= _num(v) <= _num(hi))
        if op == "gt_field_times":  # e.g. sum_insured > annual_income * 25
            other = _get(ctx, target["field"])
            return other is not None and _num(v) > _num(other) * _num(target["times"])
        x, t = _num(v), _num(target)
        return {"gt": x > t, "gte": x >= t, "lt": x < t, "lte": x <= t}[op]
    except (ArithmeticError, ValueError, TypeError, KeyError):
        return False


def validate(defn: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    bands = defn.get("bands", {})
    if not 0 < int(bands.get("approve_below", 40)) <= int(bands.get("decline_from", 70)) <= 101:
        errs.append("bands must satisfy 0 < approve_below <= decline_from <= 101")
    codes = set()
    for r in defn.get("rules", []):
        if not r.get("code"):
            errs.append("every rule needs a code")
        if r.get("code") in codes:
            errs.append(f"duplicate rule code {r.get('code')}")
        codes.add(r.get("code"))
        for c in r.get("when", []) if isinstance(r.get("when"), list) else [r.get("when")] if r.get("when") else []:
            if c.get("op", "eq") not in OPS:
                errs.append(f"{r.get('code')}: unsupported op {c.get('op')}")
        if r.get("outcome") not in (None, "REFER", "DECLINE"):
            errs.append(f"{r.get('code')}: outcome must be REFER or DECLINE")
        if not r.get("outcome") and not isinstance(r.get("weight"), (int, float)):
            errs.append(f"{r.get('code')}: weight required for scored rules")
    return errs


def score(defn: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    """ctx: {line, product_code, sum_insured, duplicate_active, declarations{...}, **risk_details}."""
    total, reasons, hard = 0, [], None
    fired: list[dict[str, Any]] = []
    for r in defn.get("rules", []):
        if r.get("lines") and ctx.get("line") not in r["lines"]:
            continue
        if r.get("products") and ctx.get("product_code") not in r["products"]:
            continue
        if ctx.get("product_code") in r.get("exclude_products", []):
            continue
        if not matches(r.get("when"), ctx):
            continue
        if r.get("outcome"):
            hard = "DECLINE" if r["outcome"] == "DECLINE" or hard == "DECLINE" else "REFER"
            reasons.append(f"{r['code']} {r.get('description', '')}".strip())
            fired.append({"code": r["code"], "weight": 0, "outcome": r["outcome"]})
            continue
        w = Decimal(str(r["weight"]))
        if r.get("per_unit_field"):
            units = _get(ctx, r["per_unit_field"]) or 0
            w = w * Decimal(str(units))
        if r.get("max_weight") is not None:
            w = min(w, Decimal(str(r["max_weight"])))
        if w <= 0:
            continue
        total += int(w)
        reasons.append(f"{r['code']} {r.get('description', '')} (+{int(w)})".strip())
        fired.append({"code": r["code"], "weight": int(w)})
    total = min(total, 100)
    bands = defn.get("bands", {})
    approve_below, decline_from = int(bands.get("approve_below", 40)), int(bands.get("decline_from", 70))
    if hard == "DECLINE" or total >= decline_from:
        decision = "DECLINE"
    elif hard == "REFER" or total >= approve_below:
        decision = "REFER"
    else:
        decision = "APPROVE"
    category = "LOW" if total < 20 else "MEDIUM" if total < approve_below else "HIGH" if total < decline_from else "VERY_HIGH"
    return {"score": total, "decision": decision, "category": category, "hard_outcome": hard, "reasons": reasons, "rules_fired": fired}


DEFAULT_RISK_RULES: dict[str, Any] = {
    "bands": {"approve_below": 40, "decline_from": 70},
    "rules": [
        {"code": "RR-01a", "description": "Age 51-55 outside core band", "lines": ["HEALTH", "LIFE"], "exclude_products": ["HLT-SNR"],
         "when": [{"field": "age", "op": "gte", "value": 51}, {"field": "age", "op": "lte", "value": 55}], "weight": 10},
        {"code": "RR-01b", "description": "Age above 55", "lines": ["HEALTH", "LIFE"], "exclude_products": ["HLT-SNR"], "when": {"field": "age", "op": "gt", "value": 55}, "weight": 20},
        {"code": "RR-01c", "description": "Eldest member above 55", "lines": ["HEALTH"], "when": {"field": "eldest_age", "op": "gt", "value": 55}, "weight": 15},
        {"code": "RR-01d", "description": "Senior above 75", "products": ["HLT-SNR"], "when": {"field": "age", "op": "gt", "value": 75}, "weight": 20},
        {"code": "RR-02", "description": "Pre-existing conditions declared", "when": {"field": "pre_existing_conditions", "op": "gte", "value": 1},
         "weight": 15, "per_unit_field": "pre_existing_conditions", "max_weight": 40},
        {"code": "RR-02b", "description": "Health disclosure made", "lines": ["HEALTH", "LIFE"],
         "when": [{"field": "declarations.health_disclosed", "op": "truthy"}, {"field": "pre_existing_conditions", "op": "falsy"}], "weight": 15},
        {"code": "RR-03", "description": "Prior claims in last year", "when": {"field": "claims_last_year", "op": "gte", "value": 1},
         "weight": 10, "per_unit_field": "claims_last_year", "max_weight": 30},
        {"code": "RR-03b", "description": "Prior claims declared", "when": {"field": "declarations.prior_claims_disclosed", "op": "truthy"}, "weight": 10},
        {"code": "RR-04a", "description": "Sum assured above life auto limit", "lines": ["LIFE"], "when": {"field": "sum_insured", "op": "gt", "value": 10000000}, "weight": 25},
        {"code": "RR-04b", "description": "Sum insured above health auto limit", "lines": ["HEALTH"], "when": {"field": "sum_insured", "op": "gt", "value": 2500000}, "weight": 25},
        {"code": "RR-04c", "description": "IDV above motor auto limit", "lines": ["MOTOR"], "when": {"field": "sum_insured", "op": "gt", "value": 5000000}, "weight": 25},
        {"code": "RR-04d", "description": "Sum insured above property auto limit", "lines": ["HOME", "COMMERCIAL"], "when": {"field": "sum_insured", "op": "gt", "value": 20000000}, "weight": 25},
        {"code": "RR-05", "description": "Hazardous occupation class 3", "when": {"field": "occupation_class", "op": "eq", "value": "3"}, "weight": 20},
        {"code": "RR-06a", "description": "High catastrophe zone", "when": {"field": "zone", "op": "eq", "value": "HIGH"}, "weight": 10},
        {"code": "RR-06b", "description": "High fire zone", "when": {"field": "fire_zone", "op": "eq", "value": "HIGH"}, "weight": 10},
        {"code": "RR-08", "description": "BMI outside 18-32", "lines": ["HEALTH", "LIFE"], "when": {"field": "bmi", "op": "outside", "value": [18, 32]}, "weight": 15},
        {"code": "RR-09", "description": "Tobacco user", "lines": ["HEALTH", "LIFE"], "when": {"field": "tobacco", "op": "truthy"}, "weight": 10},
        {"code": "RR-10", "description": "Vehicle older than 10 years", "lines": ["MOTOR"], "when": {"field": "vehicle_age", "op": "gt", "value": 10}, "weight": 15},
        {"code": "RR-FIN", "description": "Sum assured above 25x income", "lines": ["LIFE"],
         "when": {"field": "sum_insured", "op": "gt_field_times", "value": {"field": "annual_income", "times": 25}}, "weight": 30},
        {"code": "RR-07", "description": "Hazardous goods carrier", "products": ["MOT-CV-PKG"], "when": {"field": "hazardous_goods", "op": "truthy"}, "weight": 15},
        {"code": "RR-12", "description": "Duplicate active policy for the same risk", "when": {"field": "duplicate_active", "op": "truthy"}, "outcome": "REFER"},
        {"code": "RR-11", "description": "Sanctions / PEP screening hit", "when": {"field": "sanctions_hit", "op": "truthy"}, "outcome": "DECLINE"},
    ],
}
