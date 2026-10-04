"""PLT-02 [R2]: MFA (TOTP) required for Owner and GM roles.

Enforcement is a session flag set by *password* login only. Sessions made without it (PIN
device sign-in, and Django's ``force_login`` used by the test fixtures) are fully signed in.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pyotp
import pytest
from django.core.cache import cache
from django.utils import timezone
from freezegun import freeze_time
from rest_framework.test import APIClient

from apps.accounts import services
from apps.accounts.models import MfaDevice, MfaRecoveryCode
from apps.audit.models import AuditEntry
from apps.tenancy import services as tenancy_services
from conftest import PASSWORD

pytestmark = pytest.mark.django_db

T0 = "2026-10-04 12:00:00"


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    cache.clear()


def _login(client: APIClient, email: str) -> Any:
    return client.post("/api/v1/auth/login", {"email": email, "password": PASSWORD}, format="json")


def _code(secret: str, at: Any = None) -> str:
    return str(pyotp.TOTP(secret).at(at or timezone.now()))


def _enroll(client: APIClient) -> tuple[str, list[str]]:
    start = client.post("/api/v1/auth/mfa/enroll")
    assert start.status_code == 200, start.content
    secret = start.json()["secret"]
    done = client.post("/api/v1/auth/mfa/enroll/confirm", {"code": _code(secret)}, format="json")
    assert done.status_code == 200, done.content
    return secret, done.json()["recovery_codes"]


def _enrolled_owner(tenant: Any) -> tuple[str, list[str]]:
    client = APIClient()
    _login(client, tenant.user("owner").email)
    return _enroll(client)


def test_plt02_owner_without_mfa_is_limited_to_enrollment(tenant_a, api) -> None:  # type: ignore[no-untyped-def]
    body = _login(api, tenant_a.user("owner").email).json()
    assert body["mfa"] == {
        "pending": "enroll",
        "enrolled": False,
        "is_required": True,
        "recovery_codes_remaining": 0,
    }
    assert body["locations"] == []
    assert api.get("/api/v1/auth/session").status_code == 200  # exempt: the UI needs it
    for url in ("/api/v1/locations", f"/api/v1/locations/{tenant_a.location.id}/devices"):
        response = api.get(url)
        assert response.status_code == 403, url
        assert response.json()["error"]["code"] == "mfa_required"
    # Verifying is impossible before enrolling.
    assert api.post("/api/v1/auth/mfa/verify", {"code": "123456"}, format="json").status_code == 409


def test_plt02_gm_also_needs_mfa_but_server_does_not(tenant_a) -> None:  # type: ignore[no-untyped-def]
    assert _login(APIClient(), tenant_a.user("gm").email).json()["mfa"]["pending"] == "enroll"
    server = APIClient()
    assert _login(server, tenant_a.user("server").email).json()["mfa"]["pending"] is None
    assert server.get("/api/v1/locations").status_code == 200


def test_plt02_required_roles_is_a_setting(tenant_a, settings) -> None:  # type: ignore[no-untyped-def]
    settings.MFA_REQUIRED_ROLES = ["gm"]
    client = APIClient()
    assert _login(client, tenant_a.user("owner").email).json()["mfa"]["pending"] is None
    assert client.get("/api/v1/locations").status_code == 200


def test_plt02_enrollment_round_trip(tenant_a, api, django_capture_on_commit_callbacks) -> None:  # type: ignore[no-untyped-def]
    owner = tenant_a.user("owner")
    _login(api, owner.email)
    start = api.post("/api/v1/auth/mfa/enroll").json()
    assert start["otpauth_uri"].startswith("otpauth://totp/")
    assert "ORION" in start["otpauth_uri"]
    # The secret is encrypted at rest.
    stored = bytes(MfaDevice.objects.get(user=owner).secret_encrypted)
    assert start["secret"].encode() not in stored
    wrong = api.post("/api/v1/auth/mfa/enroll/confirm", {"code": "000000"}, format="json")
    assert wrong.status_code == 400
    assert wrong.json()["error"]["code"] == "invalid_mfa_code"
    with django_capture_on_commit_callbacks(execute=True):
        done = api.post(
            "/api/v1/auth/mfa/enroll/confirm", {"code": _code(start["secret"])}, format="json"
        )
    assert done.status_code == 200
    body = done.json()
    assert len(body["recovery_codes"]) == 10
    assert body["session"]["mfa"]["pending"] is None
    assert body["session"]["mfa"]["enrolled"] is True
    assert body["session"]["locations"]
    # Recovery codes are stored hashed, never in clear.
    digests = set(MfaRecoveryCode.objects.filter(user=owner).values_list("code_digest", flat=True))
    assert not any(c.replace("-", "") in digests for c in body["recovery_codes"])
    # The enrolled session is now fully signed in.
    assert api.get(f"/api/v1/locations/{tenant_a.location.id}/devices").status_code == 200
    assert AuditEntry.objects.filter(
        organization=tenant_a.org, action="auth.mfa_enrolled", object_id=str(owner.pk)
    ).exists()
    # A second enrollment is refused until another owner resets it.
    assert api.post("/api/v1/auth/mfa/enroll").status_code == 409


def test_plt02_enrolled_owner_must_verify_then_is_signed_in(tenant_a) -> None:  # type: ignore[no-untyped-def]
    with freeze_time(T0) as frozen:
        secret, _ = _enrolled_owner(tenant_a)
        frozen.tick(timedelta(seconds=60))
        client = APIClient()
        body = _login(client, tenant_a.user("owner").email).json()
        assert body["mfa"]["pending"] == "verify"
        assert body["locations"] == []
        assert client.post("/api/v1/auth/mfa/enroll").status_code == 403  # cannot re-enroll
        before = client.cookies["sessionid"].value
        ok = client.post("/api/v1/auth/mfa/verify", {"code": _code(secret)}, format="json")
        assert ok.status_code == 200, ok.content
        assert ok.json()["mfa"]["pending"] is None
        assert ok.json()["locations"]
        assert client.cookies["sessionid"].value != before  # session id rotated
        assert client.get(f"/api/v1/locations/{tenant_a.location.id}/devices").status_code == 200


def test_plt02_a_used_code_cannot_be_replayed(tenant_a) -> None:  # type: ignore[no-untyped-def]
    with freeze_time(T0) as frozen:
        secret, _ = _enrolled_owner(tenant_a)
        frozen.tick(timedelta(seconds=60))
        code = _code(secret)
        first = APIClient()
        _login(first, tenant_a.user("owner").email)
        ok = first.post("/api/v1/auth/mfa/verify", {"code": code}, format="json")
        assert ok.status_code == 200
        second = APIClient()
        _login(second, tenant_a.user("owner").email)
        replay = second.post("/api/v1/auth/mfa/verify", {"code": code}, format="json")
        assert replay.status_code == 400
        assert replay.json()["error"]["code"] == "invalid_mfa_code"


def test_plt02_wrong_codes_are_rate_limited(tenant_a) -> None:  # type: ignore[no-untyped-def]
    with freeze_time(T0) as frozen:
        secret, _ = _enrolled_owner(tenant_a)
        frozen.tick(timedelta(seconds=60))
        client = APIClient()
        _login(client, tenant_a.user("owner").email)
        for _ in range(5):
            bad = client.post("/api/v1/auth/mfa/verify", {"code": "000000"}, format="json")
            assert bad.status_code == 400
        locked = client.post("/api/v1/auth/mfa/verify", {"code": _code(secret)}, format="json")
        assert locked.status_code == 429
        assert locked.json()["error"]["code"] == "too_many_attempts"
        assert client.get("/api/v1/locations").status_code == 403


def test_plt02_recovery_code_works_once(tenant_a) -> None:  # type: ignore[no-untyped-def]
    _, codes = _enrolled_owner(tenant_a)
    first = APIClient()
    _login(first, tenant_a.user("owner").email)
    used = first.post("/api/v1/auth/mfa/verify", {"recovery_code": codes[0].lower()}, format="json")
    assert used.status_code == 200, used.content
    assert used.json()["mfa"]["recovery_codes_remaining"] == 9
    second = APIClient()
    _login(second, tenant_a.user("owner").email)
    again = second.post("/api/v1/auth/mfa/verify", {"recovery_code": codes[0]}, format="json")
    assert again.status_code == 400
    assert second.get("/api/v1/locations").status_code == 403


def test_plt02_verify_needs_exactly_one_kind_of_code(tenant_a, api) -> None:  # type: ignore[no-untyped-def]
    _login(api, tenant_a.user("owner").email)
    assert api.post("/api/v1/auth/mfa/verify", {}, format="json").status_code == 400
    both = {"code": "123456", "recovery_code": "ABCDE-FGHJK"}
    assert api.post("/api/v1/auth/mfa/verify", both, format="json").status_code == 400


def test_plt02_pin_login_is_unaffected(tenant_a) -> None:  # type: ignore[no-untyped-def]
    _enrolled_owner(tenant_a)
    device = APIClient()
    issued = tenancy_services.issue_device_code(location=tenant_a.location, kind="pos", actor=None)
    device.post("/api/v1/devices/register", {"code": issued.code, "name": "POS"}, format="json")
    body = device.post("/api/v1/auth/pin-login", {"pin": "1000"}, format="json").json()
    assert body["session_kind"] == "pin"
    assert body["mfa"]["pending"] is None
    url = f"/api/v1/locations/{tenant_a.location.id}/devices"
    assert device.get(url).status_code == 200


def test_plt02_force_login_sessions_are_fully_signed_in(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    """Documented behaviour: only password login sets the step-up flag."""
    client = client_for(tenant_a.user("owner"))
    assert client.get(f"/api/v1/locations/{tenant_a.location.id}/devices").status_code == 200


# --- Reset by another owner ----------------------------------------------------------------------


def _second_owner(tenant: Any) -> Any:
    from apps.accounts import services as accounts_services

    user = accounts_services.create_user(
        email=f"owner2@{tenant.org.slug}.test", full_name="Second Owner", password=PASSWORD
    )
    accounts_services.grant_role(user=user, organization=tenant.org, role="owner")
    return user


def _reset_url(tenant: Any, user: Any) -> str:
    return f"/api/v1/locations/{tenant.location.id}/users/{user.public_id}/mfa-reset"


def test_plt02_another_owner_resets_mfa_with_audit(  # type: ignore[no-untyped-def]
    tenant_a, client_for, django_capture_on_commit_callbacks
) -> None:
    owner = tenant_a.user("owner")
    _enrolled_owner(tenant_a)
    other = _second_owner(tenant_a)
    with django_capture_on_commit_callbacks(execute=True):
        response = client_for(other).post(_reset_url(tenant_a, owner))
    assert response.status_code == 204
    assert not MfaDevice.objects.filter(user=owner).exists()
    assert not MfaRecoveryCode.objects.filter(user=owner).exists()
    entry = AuditEntry.objects.get(organization=tenant_a.org, action="auth.mfa_reset")
    assert entry.actor_id == other.pk
    assert entry.object_id == str(owner.pk)
    # Next sign-in asks them to enroll again.
    assert _login(APIClient(), owner.email).json()["mfa"]["pending"] == "enroll"


def test_plt02_reset_permissions(tenant_a, tenant_b, client_for) -> None:  # type: ignore[no-untyped-def]
    owner = tenant_a.user("owner")
    _enrolled_owner(tenant_a)
    # Not by yourself, not by a GM, not across organizations.
    own = client_for(owner).post(_reset_url(tenant_a, owner))
    assert own.status_code == 422
    assert own.json()["error"]["code"] == "mfa_reset_self"
    assert client_for(tenant_a.user("gm")).post(_reset_url(tenant_a, owner)).status_code == 403
    assert client_for(tenant_b.user("owner")).post(_reset_url(tenant_a, owner)).status_code == 404
    foreign = f"/api/v1/locations/{tenant_b.location.id}/users/{owner.public_id}/mfa-reset"
    assert client_for(tenant_b.user("owner")).post(foreign).status_code == 404
    assert MfaDevice.objects.filter(user=owner).exists()


def test_plt02_reset_of_unenrolled_user_is_a_clear_error(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    response = client_for(tenant_a.user("owner")).post(_reset_url(tenant_a, tenant_a.user("gm")))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "mfa_not_enrolled"


def test_plt02_login_mfa_state_service(tenant_a) -> None:  # type: ignore[no-untyped-def]
    assert services.login_mfa_state(tenant_a.user("owner")) == "enroll"
    assert services.login_mfa_state(tenant_a.user("cook")) is None
