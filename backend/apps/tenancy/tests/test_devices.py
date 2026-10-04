"""PLT-04: a GM registers a tablet as a POS, KDS or Host device via a one-time code."""

from datetime import timedelta

import pytest
from freezegun import freeze_time
from rest_framework.test import APIClient

from apps.audit.models import AuditEntry

pytestmark = pytest.mark.django_db(transaction=True)


def _issue(client: APIClient, location_id, kind: str = "kds"):  # type: ignore[no-untyped-def]
    return client.post(
        f"/api/v1/locations/{location_id}/devices/codes", {"kind": kind}, format="json"
    )


def _register(code: str, client: APIClient | None = None):  # type: ignore[no-untyped-def]
    client = client or APIClient()
    return client, client.post(
        "/api/v1/devices/register", {"code": code, "name": "Grill screen"}, format="json"
    )


def test_gm_issues_code_and_tablet_registers(tenant_a, client_for, settings) -> None:  # type: ignore[no-untyped-def]
    gm = client_for(tenant_a.user("gm"))
    issued = _issue(gm, tenant_a.location.id)
    assert issued.status_code == 201
    code = issued.json()["code"]
    assert len(code) == 8

    tablet, registered = _register(code)
    assert registered.status_code == 201
    assert registered.json()["kind"] == "kds"
    assert registered.json()["location"]["id"] == str(tenant_a.location.id)
    cookie = tablet.cookies[settings.ORION_DEVICE_COOKIE]
    assert cookie["httponly"]

    current = tablet.get("/api/v1/devices/current")
    assert current.status_code == 200 and current.json()["name"] == "Grill screen"

    listed = gm.get(f"/api/v1/locations/{tenant_a.location.id}/devices").json()
    assert [d["id"] for d in listed] == [registered.json()["id"]]
    assert AuditEntry.objects.filter(action="device.registered").count() == 1


def test_code_is_single_use(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    code = _issue(client_for(tenant_a.user("gm")), tenant_a.location.id).json()["code"]
    assert _register(code)[1].status_code == 201
    second = _register(code)[1]
    assert second.status_code == 400
    assert second.json()["error"]["code"] == "invalid_device_code"


def test_code_expires_after_15_minutes(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    with freeze_time("2026-10-04 12:00:00"):
        code = _issue(client_for(tenant_a.user("gm")), tenant_a.location.id).json()["code"]
    with freeze_time("2026-10-04 12:00:00") as frozen:
        frozen.tick(timedelta(minutes=15, seconds=1))
        assert _register(code)[1].status_code == 400


def test_code_is_case_insensitive(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    code = _issue(client_for(tenant_a.user("gm")), tenant_a.location.id).json()["code"]
    assert _register(code.lower())[1].status_code == 201


def test_server_cannot_issue_codes(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    assert _issue(client_for(tenant_a.user("server")), tenant_a.location.id).status_code == 403


def test_revoke_device(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    gm = client_for(tenant_a.user("gm"))
    tablet, registered = _register(_issue(gm, tenant_a.location.id).json()["code"])
    device_id = registered.json()["id"]
    revoked = gm.post(f"/api/v1/locations/{tenant_a.location.id}/devices/{device_id}/revoke")
    assert revoked.status_code == 200 and revoked.json()["revoked_at"]
    assert tablet.get("/api/v1/devices/current").status_code == 404
    assert AuditEntry.objects.filter(action="device.revoked", actor=tenant_a.user("gm")).exists()


def test_cannot_revoke_device_of_other_location(tenant_a, tenant_b, client_for) -> None:  # type: ignore[no-untyped-def]
    _, registered = _register(
        _issue(client_for(tenant_b.user("gm")), tenant_b.location.id).json()["code"]
    )
    gm_a = client_for(tenant_a.user("gm"))
    response = gm_a.post(
        f"/api/v1/locations/{tenant_a.location.id}/devices/{registered.json()['id']}/revoke"
    )
    assert response.status_code == 404


def test_unregistered_browser_has_no_current_device(api) -> None:  # type: ignore[no-untyped-def]
    assert api.get("/api/v1/devices/current").status_code == 404


def test_location_has_timezone_currency_tax_and_cutoff(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    """PLT-01 AC: a location has timezone, currency, tax settings and business-day cutoff."""
    body = (
        client_for(tenant_a.user("server")).get(f"/api/v1/locations/{tenant_a.location.id}").json()
    )
    assert body["timezone"] == "America/New_York"
    assert body["currency"] == "USD"
    assert body["prices_include_tax"] is False
    assert body["business_day_cutoff"] == "04:00:00"
