"""PLT-02 authentication and PLT-03 permissions."""

import re

import pytest
from django.core import mail
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.tenancy import services as tenancy_services
from conftest import PASSWORD

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    cache.clear()


def _login(client: APIClient, email: str, password: str = PASSWORD, ip: str = "10.0.0.1"):  # type: ignore[no-untyped-def]
    return client.post(
        "/api/v1/auth/login", {"email": email, "password": password}, format="json", REMOTE_ADDR=ip
    )


def test_login_returns_session_with_locations_and_permissions(tenant_a, api) -> None:  # type: ignore[no-untyped-def]
    # A shift manager: owners and GMs owe a second factor first (PLT-02 R2, test_mfa.py).
    response = _login(api, tenant_a.user("shift_manager").email)
    assert response.status_code == 200
    body = response.json()
    assert body["session_kind"] == "password"
    assert body["user"]["email"] == tenant_a.user("shift_manager").email
    assert body["mfa"]["pending"] is None
    [loc] = body["locations"]
    assert loc["location"]["id"] == str(tenant_a.location.id)
    assert loc["roles"] == ["shift_manager"]
    assert "orders.void_sent_item" in loc["permissions"]
    assert api.get("/api/v1/auth/session").status_code == 200


def test_login_is_case_insensitive_on_email(tenant_a, api) -> None:  # type: ignore[no-untyped-def]
    assert _login(api, tenant_a.user("gm").email.upper()).status_code == 200


def test_wrong_password_is_a_clear_400(tenant_a, api) -> None:  # type: ignore[no-untyped-def]
    response = _login(api, tenant_a.user("gm").email, "wrong-password")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_credentials"


def test_login_locks_after_5_failures_per_account_and_ip(tenant_a, api) -> None:  # type: ignore[no-untyped-def]
    """AC: Login rate-limited (5 failures / 15 min / account+IP)."""
    email = tenant_a.user("gm").email
    for _ in range(5):
        assert _login(api, email, "wrong-password").status_code == 400
    locked = _login(api, email)  # even the right password is refused now
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "too_many_attempts"
    # A different IP for the same account is not locked.
    assert _login(APIClient(), email, ip="10.0.0.2").status_code == 200


def test_csrf_is_enforced_for_session_writes(tenant_a) -> None:  # type: ignore[no-untyped-def]
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(tenant_a.user("gm"))
    assert client.post("/api/v1/auth/logout").status_code == 403
    token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    assert client.post("/api/v1/auth/logout", HTTP_X_CSRFTOKEN=token).status_code == 204


def test_csrf_is_enforced_for_public_writes(tenant_a) -> None:  # type: ignore[no-untyped-def]
    client = APIClient(enforce_csrf_checks=True)
    body = {"email": tenant_a.user("gm").email, "password": PASSWORD}
    assert client.post("/api/v1/auth/login", body, format="json").status_code == 403
    token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    response = client.post("/api/v1/auth/login", body, format="json", HTTP_X_CSRFTOKEN=token)
    assert response.status_code == 200


def test_logout_ends_session(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    client = client_for(tenant_a.user("server"))
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get("/api/v1/auth/session").status_code == 401


def test_inactive_user_cannot_log_in(tenant_a, api) -> None:  # type: ignore[no-untyped-def]
    user = tenant_a.user("server")
    user.is_active = False
    user.save()
    assert _login(api, user.email).status_code == 400


def test_password_reset_round_trip(tenant_a, api) -> None:  # type: ignore[no-untyped-def]
    user = tenant_a.user("server")
    response = api.post("/api/v1/auth/password-reset", {"email": user.email}, format="json")
    assert response.status_code == 202
    [message] = mail.outbox
    uid, token = re.search(r"uid=([^&]+)&token=(\S+)", message.body).groups()  # type: ignore[union-attr]
    new_password = "a-brand-new-passphrase"
    confirm = api.post(
        "/api/v1/auth/password-reset/confirm",
        {"uid": uid, "token": token, "new_password": new_password},
        format="json",
    )
    assert confirm.status_code == 200
    assert _login(api, user.email, new_password).status_code == 200
    # The link is single-use: the token is bound to the old password hash.
    again = api.post(
        "/api/v1/auth/password-reset/confirm",
        {"uid": uid, "token": token, "new_password": "another-passphrase-1"},
        format="json",
    )
    assert again.status_code == 400


def test_password_reset_does_not_reveal_unknown_emails(api) -> None:  # type: ignore[no-untyped-def]
    response = api.post("/api/v1/auth/password-reset", {"email": "nobody@x.test"}, format="json")
    assert response.status_code == 202
    assert mail.outbox == []


def test_role_without_permission_gets_403(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    url = f"/api/v1/locations/{tenant_a.location.id}/devices"
    assert client_for(tenant_a.user("server")).get(url).status_code == 403
    assert client_for(tenant_a.user("gm")).get(url).status_code == 200
    # Org-wide owner reaches the location without a location-level membership.
    assert client_for(tenant_a.user("owner")).get(url).status_code == 200


# --- PIN login on registered devices -------------------------------------------------------


def _register_device(location, kind: str = "pos") -> APIClient:  # type: ignore[no-untyped-def]
    client = APIClient()
    issued = tenancy_services.issue_device_code(location=location, kind=kind, actor=None)
    response = client.post(
        "/api/v1/devices/register", {"code": issued.code, "name": "Front POS"}, format="json"
    )
    assert response.status_code == 201
    return client


def _pin(client: APIClient, pin: str):  # type: ignore[no-untyped-def]
    return client.post("/api/v1/auth/pin-login", {"pin": pin}, format="json")


def test_pin_login_on_registered_device(tenant_a) -> None:  # type: ignore[no-untyped-def]
    device = _register_device(tenant_a.location)
    response = _pin(device, "1444")  # server is the 5th role -> 1000 + 4*111
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["session_kind"] == "pin"
    assert body["user"]["email"] == tenant_a.user("server").email
    assert body["device"]["kind"] == "pos"
    assert [loc["location"]["id"] for loc in body["locations"]] == [str(tenant_a.location.id)]


def test_pin_login_requires_registered_device(tenant_a, api) -> None:  # type: ignore[no-untyped-def]
    """AC: POS PIN login works only on a device registered to that location."""
    response = _pin(api, "1444")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "device_not_registered"


def test_pin_from_another_org_does_not_work(tenant_a, tenant_b) -> None:  # type: ignore[no-untyped-def]
    device = _register_device(tenant_b.location)
    # Same PIN digits exist in both orgs, but resolve to Org B's user on Org B's device.
    response = _pin(device, "1444")
    assert response.json()["user"]["email"] == tenant_b.user("server").email


def test_pin_requires_membership_at_device_location(tenant_a) -> None:  # type: ignore[no-untyped-def]
    other = tenancy_services.create_location(brand=tenant_a.location.brand, name="Second Site")
    device = _register_device(other)
    # The server works only at the main location, so their PIN is refused at the second site.
    assert _pin(device, "1444").status_code == 400
    # The org-wide owner (PIN 1000) can sign in there.
    assert _pin(device, "1000").status_code == 200


def test_pin_session_is_bound_to_its_location(tenant_a) -> None:  # type: ignore[no-untyped-def]
    other = tenancy_services.create_location(brand=tenant_a.location.brand, name="Second Site")
    device = _register_device(tenant_a.location)
    assert _pin(device, "1000").status_code == 200  # owner can reach every location...
    assert device.get(f"/api/v1/locations/{tenant_a.location.id}").status_code == 200
    # ...but a PIN session only reaches the device's own location.
    assert device.get(f"/api/v1/locations/{other.id}").status_code == 404


def test_pin_session_does_not_work_without_its_device_cookie(tenant_a, settings) -> None:  # type: ignore[no-untyped-def]
    device = _register_device(tenant_a.location)
    assert _pin(device, "1444").status_code == 200
    device.cookies.pop(settings.ORION_DEVICE_COOKIE)
    assert device.get("/api/v1/auth/session").status_code == 401


def test_pin_lockout_per_device(tenant_a) -> None:  # type: ignore[no-untyped-def]
    device = _register_device(tenant_a.location)
    for _ in range(10):
        assert _pin(device, "9876").status_code == 400
    assert _pin(device, "1444").status_code == 429


def test_revoked_device_cannot_pin_login(tenant_a) -> None:  # type: ignore[no-untyped-def]
    device = _register_device(tenant_a.location)
    current = device.get("/api/v1/devices/current").json()
    from apps.tenancy.models import Device

    tenancy_services.revoke_device(device=Device.objects.get(pk=current["id"]), actor=None)
    assert _pin(device, "1444").status_code == 403
