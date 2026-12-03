from decimal import Decimal

import pytest
from app.rating import RatingError, calculate, validate_definition
from app.risk import DEFAULT_RISK_RULES, matches, score, validate
from insurasafe_common.catalog import PRODUCTS


def sample_inputs(p):
    rd = {}
    for k, v in p["risk_schema"]["properties"].items():
        if "enum" in v:
            rd[k] = v["enum"][0]
        elif v["type"] == "boolean":
            rd[k] = k == "microchipped"
        elif v["type"] in ("integer", "number"):
            rd[k] = max(v["minimum"], min(v["maximum"], 30)) if "age" in k else v["minimum"]
        else:
            rd[k] = "X"
    return {"sum_insured": str(p["si"][0]), "term_years": 10 if p["code"] == "LIF-TERM" else 1, "channel": "WEB", "risk_details": rd}


@pytest.mark.parametrize("product", PRODUCTS, ids=lambda p: p["code"])
def test_every_catalog_product_rates(product):
    assert validate_definition(product["rating"]) == []
    res = calculate(product["rating"], sample_inputs(product), ruleset_id="r", ruleset_version="1", currency="INR")
    assert Decimal(res["total_premium"]) >= Decimal(product["rating"]["min_premium"])
    assert Decimal(res["total_premium"]) == Decimal(res["net_premium"]) + sum(Decimal(t["amount"]) for t in res["taxes"])


def test_premium_monotonic_in_sum_insured():
    p = next(x for x in PRODUCTS if x["code"] == "MOT-PC-COMP")
    lo = calculate(p["rating"], {**sample_inputs(p), "sum_insured": "300000"}, ruleset_id="r", ruleset_version="1", currency="INR")
    hi = calculate(p["rating"], {**sample_inputs(p), "sum_insured": "900000"}, ruleset_id="r", ruleset_version="1", currency="INR")
    assert Decimal(hi["total_premium"]) > Decimal(lo["total_premium"])


def test_out_of_range_sum_insured_rejected():
    p = next(x for x in PRODUCTS if x["code"] == "HLT-IND")
    with pytest.raises(RatingError) as e:
        calculate(p["rating"], {**sample_inputs(p), "sum_insured": "1000"}, ruleset_id="r", ruleset_version="1", currency="INR")
    assert e.value.code == "QUOTE_PRODUCT_INELIGIBLE"


def test_unknown_rider_rejected():
    p = next(x for x in PRODUCTS if x["code"] == "CYB-PERS")
    with pytest.raises(RatingError):
        calculate(p["rating"], {**sample_inputs(p), "riders": ["ZERO_DEP"]}, ruleset_id="r", ruleset_version="1", currency="INR")


def test_prohibited_rating_factor_rejected():
    bad = {"basis": "FLAT", "flat_base": 100, "factors": [{"code": "X", "field": "religion", "map": {"*": 1}}]}
    assert any("prohibited" in e for e in validate_definition(bad))


def test_discount_cap_respected():
    p = next(x for x in PRODUCTS if x["code"] == "MOT-PC-COMP")
    inp = sample_inputs(p)
    inp["risk_details"].update(previous_ncb_pct="50", anti_theft_device=True)
    res = calculate(p["rating"], inp, ruleset_id="r", ruleset_version="1", currency="INR")
    total_disc = sum(Decimal(d["amount"]) for d in res["discounts"])
    assert total_disc <= Decimal(res["base_premium"]) * 2  # bounded by loaded premium x 50 % cap


def test_default_risk_rules_valid():
    assert validate(DEFAULT_RISK_RULES) == []


def test_low_risk_motor_auto_approves():
    r = score(DEFAULT_RISK_RULES, {"line": "MOTOR", "product_code": "MOT-PC-COMP", "sum_insured": "600000", "vehicle_age": 3, "claims_last_year": 0, "declarations": {}})
    assert r["decision"] == "APPROVE" and r["score"] == 0 and r["category"] == "LOW"


def test_health_risk_refers():
    r = score(DEFAULT_RISK_RULES, {"line": "HEALTH", "product_code": "HLT-IND", "sum_insured": "1000000", "age": 52, "tobacco": True,
                                   "pre_existing_conditions": 2, "declarations": {"health_disclosed": True}})
    assert r["decision"] == "REFER" and r["score"] == 10 + 30 + 10


def test_hard_rules_override_score():
    r = score(DEFAULT_RISK_RULES, {"line": "MOTOR", "product_code": "MOT-PC-COMP", "sum_insured": "1", "duplicate_active": True, "declarations": {}})
    assert r["decision"] == "REFER" and r["hard_outcome"] == "REFER"
    r = score(DEFAULT_RISK_RULES, {"line": "LIFE", "product_code": "LIF-TERM", "sum_insured": "1", "sanctions_hit": True, "declarations": {}})
    assert r["decision"] == "DECLINE"


def test_financial_underwriting_rule():
    ctx = {"line": "LIFE", "product_code": "LIF-TERM", "sum_insured": "50000000", "annual_income": 1000000, "declarations": {}}
    assert any(f["code"] == "RR-FIN" for f in score(DEFAULT_RISK_RULES, ctx)["rules_fired"])


def test_condition_operators():
    assert matches({"field": "bmi", "op": "outside", "value": [18, 32]}, {"bmi": 35})
    assert not matches({"field": "bmi", "op": "outside", "value": [18, 32]}, {"bmi": 25})
    assert matches([{"field": "a", "op": "gte", "value": 1}, {"field": "b", "op": "in", "value": ["X"]}], {"a": 2, "b": "X"})
    assert not matches({"field": "missing", "op": "gt", "value": 1}, {})


def test_invalid_risk_ruleset_detected():
    errs = validate({"bands": {"approve_below": 80, "decline_from": 50}, "rules": [{"code": "A", "when": {"field": "x", "op": "regex"}, "weight": 1}]})
    assert len(errs) == 2
