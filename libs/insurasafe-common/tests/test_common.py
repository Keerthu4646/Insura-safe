from insurasafe_common.events import _matches, topics_for
from insurasafe_common.ids import money_str, new_id, q2
from insurasafe_common.pii import redact, redact_obj


def test_ids_and_money():
    assert new_id("pol").startswith("pol_") and len(new_id("pol")) == 30
    assert money_str("10.005") == "10.01" and str(q2("2.344")) == "2.34"


def test_pii_redaction_keeps_business_ids():
    out = redact("Mail asha@example.com, PAN ABCDE1234F, card 4111 1111 1111 1111, policy POL-MOT-2026-000123")
    assert "asha@" not in out and "ABCDE1234F" not in out and "4111" not in out and "POL-MOT-2026-000123" in out
    assert redact_obj({"password": "x", "nested": {"token": "y"}})["nested"]["token"] == "[REDACTED]"


def test_event_pattern_matching():
    assert _matches("claims.*", "claims.claim.approved.v1") and _matches("*", "x") and not _matches("policy.policy.issued.v1", "policy.policy.lapsed.v1")
    assert topics_for({"policy.proposal.*": None, "claims.claim.x": None}) == ["claims", "policy"]
