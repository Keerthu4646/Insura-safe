from decimal import Decimal

import pytest
from app.domain import POLICY_TRANSITIONS, PROPOSAL_TRANSITIONS, IllegalTransition, decision_for, risk_score, transition


def test_policy_state_machine():
    transition(POLICY_TRANSITIONS, "ACTIVE", "CANCELLED")
    transition(POLICY_TRANSITIONS, "GRACE", "ACTIVE")
    with pytest.raises(IllegalTransition):
        transition(POLICY_TRANSITIONS, "CANCELLED", "ACTIVE")
    with pytest.raises(IllegalTransition):
        transition(PROPOSAL_TRANSITIONS, "DECLINED", "ISSUED")


def test_decision_bands():
    assert decision_for(39, None) == "APPROVED"
    assert decision_for(40, None) == "REFERRED"
    assert decision_for(70, None) == "DECLINED"
    assert decision_for(0, "REFER") == "REFERRED"


def test_local_fallback_scoring_matches_central_rules():
    s, reasons, hard = risk_score("HEALTH", "HLT-IND", Decimal(1000000), {"age": 52, "tobacco": True, "pre_existing_conditions": 2},
                                  duplicate_active=False, declarations={})
    assert s == 50 and hard is None and len(reasons) == 3
