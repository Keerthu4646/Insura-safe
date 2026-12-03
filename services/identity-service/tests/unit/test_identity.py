from app.routes import check_password_policy
from insurasafe_common.errors import ApiError
import pytest


@pytest.mark.parametrize("pw", ["short1", "password1234", "alllettersonlyhere", "asha123456789xyz"])
def test_weak_passwords_rejected(pw):
    with pytest.raises(ApiError):
        check_password_policy(pw, "asha@example.com")


def test_strong_password_accepted():
    check_password_policy("Blue-Ocean-2026!", "asha@example.com")


def test_entra_role_mapping_defaults_to_customer():
    from app.routes import entra_roles

    assert entra_roles({"roles": ["InsuraSafe.Underwriter", "Unknown"]}) == ["UNDERWRITER"]
    assert entra_roles({}) == ["CUSTOMER"]
