import re

import pytest
from django.core import mail
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User

from .conftest import client_for, code, make_user

pytestmark = pytest.mark.django_db
PASSWORD = "a-Strong-pass-1"
AUTH = "/api/v1/auth/"


def login(email="cara@example.com", password=PASSWORD):
    return APIClient().post(f"{AUTH}login/", {"email": email, "password": password})


def bearer(access):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    return client


def emailed_token(name="token"):
    return re.search(rf"{name}=([^&\s]+)", mail.outbox[-1].body)[1]


def test_register_confirm_email_and_sign_in():
    data = {"full_name": "New Person", "email": "New@Example.com", "password": "quite-Long-pass9"}
    assert APIClient().post(f"{AUTH}register/", data).status_code == 201
    user = User.objects.get(email="new@example.com")
    assert user.email_verified_at is None
    assert not user.is_staff

    token = emailed_token()
    assert APIClient().post(f"{AUTH}verify-email/", {"token": token}).status_code == 200
    user.refresh_from_db()
    assert user.email_verified_at

    response = login("NEW@example.com", "quite-Long-pass9")
    assert response.status_code == 200
    assert bearer(response.data["access"]).get("/api/v1/me/").data["email"] == "new@example.com"


def test_register_does_not_reveal_or_change_existing_account(customer):
    data = {"full_name": "Intruder", "email": customer.email, "password": "quite-Long-pass9"}
    fresh = {**data, "email": "unused@example.com"}
    taken = APIClient().post(f"{AUTH}register/", data)
    free = APIClient().post(f"{AUTH}register/", fresh)
    assert (taken.status_code, taken.data) == (free.status_code, free.data)
    customer.refresh_from_db()
    assert customer.full_name == "Cara Customer"
    assert customer.check_password(PASSWORD)


def test_register_cannot_set_privileges():
    APIClient().post(
        f"{AUTH}register/",
        {
            "full_name": "Sly",
            "email": "sly@example.com",
            "password": "quite-Long-pass9",
            "is_staff": True,
            "is_superuser": True,
        },
    )
    user = User.objects.get(email="sly@example.com")
    assert not user.is_staff
    assert not user.is_superuser


def test_weak_password_is_rejected():
    response = APIClient().post(
        f"{AUTH}register/", {"full_name": "A", "email": "a@example.com", "password": "12345678"}
    )
    assert response.status_code == 400
    assert "password" in response.data["error"]["fields"]


def test_wrong_password_and_unknown_email_look_the_same(customer):
    wrong, unknown = login(password="nope"), login("nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.data == unknown.data
    assert code(wrong) == "invalid_credentials"


def test_lockout_after_repeated_failures(customer):
    for _ in range(8):
        login(password="nope")
    response = login()
    assert response.status_code == 429
    assert code(response) == "rate_limited"


def test_refresh_token_works_only_once(customer):
    refresh = login().data["refresh"]
    first = APIClient().post(f"{AUTH}refresh/", {"refresh": refresh})
    assert first.status_code == 200
    assert first.data["refresh"] != refresh
    again = APIClient().post(f"{AUTH}refresh/", {"refresh": refresh})
    assert again.status_code == 401
    assert code(again) == "token_invalid"


def test_logout_revokes_refresh_token(customer):
    tokens = login().data
    response = bearer(tokens["access"]).post(f"{AUTH}logout/", {"refresh": tokens["refresh"]})
    assert response.status_code == 204
    response = APIClient().post(f"{AUTH}refresh/", {"refresh": tokens["refresh"]})
    assert response.status_code == 401


def test_password_change_ends_all_other_sessions(customer):
    first, second = login().data, login().data
    # Also a session that was refreshed, whose newer token must be revoked too.
    rotated = APIClient().post(f"{AUTH}refresh/", {"refresh": second["refresh"]}).data
    response = bearer(first["access"]).post(
        f"{AUTH}password/change/",
        {"current_password": PASSWORD, "new_password": "another-Long-pass7"},
    )
    assert response.status_code == 200
    for old in (first["refresh"], rotated["refresh"]):
        assert APIClient().post(f"{AUTH}refresh/", {"refresh": old}).status_code == 401
    assert bearer(rotated["access"]).get("/api/v1/me/").status_code == 401
    assert bearer(response.data["access"]).get("/api/v1/me/").status_code == 200


def test_password_reset_flow_and_single_use(customer):
    known = APIClient().post(f"{AUTH}password/forgot/", {"email": customer.email})
    unknown = APIClient().post(f"{AUTH}password/forgot/", {"email": "nobody@example.com"})
    assert known.data == unknown.data
    assert len(mail.outbox) == 1
    data = {
        "uid": emailed_token("uid"),
        "token": emailed_token(),
        "new_password": "another-Long-pass7",
    }
    assert APIClient().post(f"{AUTH}password/reset/", data).status_code == 200
    assert login(password="another-Long-pass7").status_code == 200
    assert APIClient().post(f"{AUTH}password/reset/", data).status_code == 400


def test_email_changes_only_after_new_address_is_confirmed(customer):
    client = client_for(customer)
    client.post("/api/v1/me/email/", {"new_email": "cara.new@example.com", "password": PASSWORD})
    customer.refresh_from_db()
    assert customer.email == "cara@example.com"
    assert mail.outbox[-1].to == ["cara.new@example.com"]
    APIClient().post(f"{AUTH}verify-email/", {"token": emailed_token()})
    customer.refresh_from_db()
    assert customer.email == "cara.new@example.com"


def test_profile_update_ignores_protected_fields(customer):
    response = client_for(customer).patch(
        "/api/v1/me/", {"full_name": "Cara C", "email": "x@example.com", "is_staff": True}
    )
    assert response.status_code == 200
    customer.refresh_from_db()
    assert (customer.full_name, customer.email) == ("Cara C", "cara@example.com")
    assert not customer.is_staff


def test_inactive_user_cannot_sign_in():
    make_user("gone@example.com", is_active=False)
    assert login("gone@example.com").status_code == 401


def test_forwarded_address_is_ignored_without_trusted_proxy(rf):
    from apps.common.network import client_ip

    request = rf.get("/", HTTP_X_FORWARDED_FOR="1.1.1.1, 2.2.2.2", REMOTE_ADDR="9.9.9.9")
    assert client_ip(request) == "9.9.9.9"
    with override_settings(TRUSTED_PROXY_COUNT=1):
        assert client_ip(request) == "2.2.2.2"


def test_errors_share_one_shape():
    response = APIClient().get("/api/v1/me/")
    assert response.status_code == 401
    assert set(response.data["error"]) == {"code", "message", "fields"}


def test_memberships_carry_what_the_console_needs(shop):
    memberships = client_for(shop.owner).get("/api/v1/me/").data["memberships"]
    assert [dict(item) for item in memberships] == [
        {
            "business": shop.business.slug,
            "business_name": shop.business.name,
            "business_status": "APPROVED",
            "role": "OWNER",
            "timezone": shop.business.timezone,
            "currency": shop.business.currency,
        }
    ]
