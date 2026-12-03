from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from app.main import Claim, PolicyRef, triage


def _claim(amount, loss):
    return Claim(amount_claimed=Decimal(amount), loss_date=loss, flags=[], sla_due_at=datetime.now(UTC))


def test_fast_track_for_clean_small_claim():
    pol = PolicyRef(start_date=date.today() - timedelta(days=200), sum_insured=Decimal(500000))
    c = _claim(10000, date.today())
    triage(c, pol, prior_claims=0, late_days=0)
    assert c.route == "FAST_TRACK" and c.fraud_score == 0


def test_siu_for_suspicious_claim():
    pol = PolicyRef(start_date=date.today() - timedelta(days=5), sum_insured=Decimal(100000))
    c = _claim(95000, date.today())
    triage(c, pol, prior_claims=1, late_days=3)
    assert c.route == "SIU" and {"EARLY_CLAIM", "AMOUNT_NEAR_SI", "MULTIPLE_CLAIMS_12M", "LATE_INTIMATION"} <= set(c.flags)
