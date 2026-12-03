import hashlib
import hmac
from datetime import date

from app.main import _add_months, settings, sign


def test_add_months_handles_month_ends():
    assert _add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert _add_months(date(2026, 11, 15), 3) == date(2027, 2, 15)


def test_webhook_signature_is_hmac_sha256():
    body = b'{"event_id":"1"}'
    assert sign(body) == hmac.new(settings.PAYMENT_WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
