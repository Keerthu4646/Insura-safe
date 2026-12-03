"""Pure, deterministic rating engine (PR-01..08). No I/O. Decimal arithmetic only."""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from insurasafe_common.ids import d, q2

PROHIBITED_FACTORS = {"religion", "caste", "ethnicity", "race", "nationality_origin", "sexual_orientation"}
PLAN_LOADING_DEFAULT = {"ANNUAL": 0, "HALF_YEARLY": 2, "QUARTERLY": 3, "MONTHLY": 5}


class RatingError(ValueError):
    def __init__(self, code: str, message: str, field: str = "") -> None:
        super().__init__(message)
        self.code, self.field = code, field


def _get(inputs: dict[str, Any], field: str) -> Any:
    cur: Any = inputs
    for part in field.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def _factor(f: dict[str, Any], inputs: dict[str, Any]) -> tuple[Decimal, str]:
    val = _get(inputs, f["field"])
    if val is None:
        if "default" in f:
            return d(f["default"]), f"{f['code']}: default x{f['default']}"
        raise RatingError("RATING_INPUT_MISSING", f"Missing rating input '{f['field']}'", f"risk_details.{f['field']}")
    if "bands" in f:
        x = d(val)
        for b in f["bands"]:
            if d(b["min"]) <= x <= d(b["max"]):
                if f.get("multiply_by_value"):
                    return x, f"{f['code']}: x{val}"
                return d(b["factor"]), f"{f['code']}: {val} in [{b['min']}-{b['max']}] x{b['factor']}"
        raise RatingError("QUOTE_PRODUCT_INELIGIBLE", f"'{f['field']}'={val} is outside the rated range", f"risk_details.{f['field']}")
    key = str(val).lower() if isinstance(val, bool) else str(val)
    m = f["map"]
    if key in m:
        return d(m[key]), f"{f['code']}: {key} x{m[key]}"
    if "*" in m:
        return d(m["*"]), f"{f['code']}: {key} x{m['*']}"
    raise RatingError("RATING_INPUT_INVALID", f"Unsupported value '{val}' for '{f['field']}'", f"risk_details.{f['field']}")


def _cond(cond: dict[str, Any] | None, inputs: dict[str, Any]) -> bool:
    if not cond:
        return True
    v = _get(inputs, cond["field"])
    if v is None:
        return False
    if "eq" in cond:
        return str(v).lower() == str(cond["eq"]).lower()
    if "in" in cond:
        return str(v) in [str(x) for x in cond["in"]]
    if "gte" in cond:
        return d(v) >= d(cond["gte"])
    if "lte" in cond:
        return d(v) <= d(cond["lte"])
    if "truthy" in cond:
        return bool(v) is bool(cond["truthy"])
    return False


def validate_definition(defn: dict[str, Any]) -> list[str]:
    errs = []
    if defn.get("basis") not in ("PER_MILLE_SI", "FLAT"):
        errs.append("basis must be PER_MILLE_SI or FLAT")
    for f in defn.get("factors", []):
        if f.get("field", "").split(".")[-1].lower() in PROHIBITED_FACTORS:
            errs.append(f"prohibited rating factor: {f['field']} (CMP-11)")
        if "bands" not in f and "map" not in f:
            errs.append(f"factor {f.get('code')} needs bands or map")
    for t in defn.get("taxes", []):
        if not 0 <= float(t.get("rate_pct", 0)) <= 50:
            errs.append("tax rate out of range")
    if d(defn.get("min_premium", 0)) < 0:
        errs.append("min_premium must be >= 0")
    return errs


def calculate(defn: dict[str, Any], inputs: dict[str, Any], *, ruleset_id: str, ruleset_version: str, currency: str) -> dict[str, Any]:
    """inputs: {sum_insured, term_years, payment_plan, riders[], channel, risk_details{...}} (risk_details merged at top level)."""
    flat = {**inputs.get("risk_details", {}), **{k: v for k, v in inputs.items() if k != "risk_details"}}
    si = d(flat.get("sum_insured", 0))
    lim = defn.get("si_limits")
    if lim and not d(lim["min"]) <= si <= d(lim["max"]):
        raise RatingError("QUOTE_PRODUCT_INELIGIBLE", f"Sum insured must be between {lim['min']} and {lim['max']}", "sum_insured")
    for rule in defn.get("eligibility", []):
        if not _cond(rule, flat):
            raise RatingError("QUOTE_PRODUCT_INELIGIBLE", rule.get("message", "Not eligible for this product"),
                              f"risk_details.{rule['field']}")
    explanations: list[str] = []
    rate = d(defn.get("base_rate", 0))
    if defn.get("base_by"):
        bb = defn["base_by"]
        key = str(_get(flat, bb["field"]))
        if key not in bb["map"]:
            raise RatingError("RATING_INPUT_INVALID", f"Unsupported {bb['field']} '{key}'", f"risk_details.{bb['field']}")
        rate = d(bb["map"][key])
    if defn["basis"] == "PER_MILLE_SI":
        base = si / 1000 * rate
        explanations.append(f"Base: {si} / 1000 x {rate} per mille = {q2(base)}")
    else:
        base = d(defn.get("flat_base", 0)) if not defn.get("base_by") else rate
        explanations.append(f"Base: flat {q2(base)}")
    term = int(flat.get("term_years") or 1)
    if defn.get("term_multiplies") and term > 1:
        base *= term
        explanations.append(f"Term: x{term} years")
    loaded = base
    loadings = []
    for f in defn.get("factors", []):
        fac, why = _factor(f, flat)
        explanations.append(why)
        delta = loaded * (fac - 1)
        loaded = loaded * fac
        if delta != 0:
            loadings.append({"code": f["code"], "amount": f"{q2(delta):.2f}"})
    riders_out = []
    rider_total = Decimal(0)
    selected = set(flat.get("riders") or [])
    rider_defs = {r["rider_code"]: r for r in defn.get("riders", [])}
    unknown = selected - set(rider_defs)
    if unknown:
        raise RatingError("RIDER_NOT_AVAILABLE", f"Riders not available for this product: {', '.join(sorted(unknown))}", "riders")
    for code in sorted(selected):
        r = rider_defs[code]
        amt = {"PCT_OF_BASE": loaded * d(r["rate"]) / 100, "PER_MILLE_SI": si / 1000 * d(r["rate"]), "FLAT": d(r["rate"])}[r["basis"]]
        rider_total += amt
        riders_out.append({"code": code, "amount": f"{q2(amt):.2f}"})
        explanations.append(f"Rider {code}: {q2(amt)}")
    gross = loaded + rider_total
    discounts_out = []
    disc_total = Decimal(0)
    cap_total = d(defn.get("total_discount_cap_pct", 50))
    for disc in sorted(defn.get("discounts", []), key=lambda x: x.get("priority", 100)):
        if not _cond(disc.get("when"), flat):
            continue
        pct = d(_get(flat, disc["field"]) or 0) if disc.get("type") == "field_pct" else d(disc.get("pct", 0))
        pct = min(pct, d(disc.get("cap_pct", 100)))
        if pct <= 0:
            continue
        remaining_pct = cap_total - (disc_total / loaded * 100 if loaded else 0)
        pct = min(pct, max(remaining_pct, Decimal(0)))
        amt = loaded * pct / 100
        if amt > 0:
            disc_total += amt
            discounts_out.append({"code": disc["code"], "amount": f"{q2(amt):.2f}"})
            explanations.append(f"Discount {disc['code']}: {q2(pct)}% = -{q2(amt)}")
    net = gross - disc_total
    mn, mx = d(defn.get("min_premium", 0)), d(defn.get("max_premium", 10**12))
    if net < mn:
        explanations.append(f"Minimum premium applied: {mn}")
        net = mn
    if net > mx:
        raise RatingError("QUOTE_REFER_TO_UNDERWRITER", "Premium exceeds automatic quoting limit; please contact us")
    plan = flat.get("payment_plan") or "ANNUAL"
    plan_pct = d(defn.get("plan_loadings", PLAN_LOADING_DEFAULT).get(plan, 0))
    if plan_pct:
        pl = net * plan_pct / 100
        net += pl
        loadings.append({"code": f"PLAN_{plan}", "amount": f"{q2(pl):.2f}"})
        explanations.append(f"Instalment loading {plan}: {plan_pct}%")
    net = q2(net)
    taxes = []
    tax_total = Decimal(0)
    for t in defn.get("taxes", []):
        amt = q2(net * d(t["rate_pct"]) / 100)
        tax_total += amt
        taxes.append({"code": t["tax_code"], "rate_pct": float(t["rate_pct"]), "amount": f"{amt:.2f}"})
    return {
        "base_premium": f"{q2(base):.2f}", "loadings": loadings, "discounts": discounts_out, "riders": riders_out,
        "net_premium": f"{net:.2f}", "taxes": taxes, "total_premium": f"{q2(net + tax_total):.2f}", "currency": currency,
        "ruleset_id": ruleset_id, "ruleset_version": ruleset_version, "explanations": explanations,
    }
