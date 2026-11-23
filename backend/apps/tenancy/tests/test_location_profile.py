"""PLT-01: a location has timezone, currency and a business-day cutoff the GM can edit."""

import pytest

from apps.audit.models import AuditEntry

pytestmark = pytest.mark.django_db(transaction=True)


def _url(location) -> str:  # type: ignore[no-untyped-def]
    return f"/api/v1/locations/{location.id}"


def test_gm_edits_profile_and_it_is_audited(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    gm = client_for(tenant_a.user("gm"))
    res = gm.patch(
        _url(tenant_a.location),
        {"timezone": "Asia/Kathmandu", "business_day_cutoff": "05:30:00", "address": "Thamel"},
        format="json",
    )
    assert res.status_code == 200
    body = res.json()
    assert body["timezone"] == "Asia/Kathmandu"
    assert body["business_day_cutoff"] == "05:30:00"
    assert body["address"] == "Thamel"
    entry = AuditEntry.objects.get(action="location.profile_updated")
    assert entry.after["timezone"] == "Asia/Kathmandu"


def test_invalid_timezone_and_currency_are_rejected(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    gm = client_for(tenant_a.user("gm"))
    assert (
        gm.patch(_url(tenant_a.location), {"timezone": "Mars/Base"}, format="json").status_code
        == 400
    )
    assert gm.patch(_url(tenant_a.location), {"currency": "12"}, format="json").status_code == 400


def test_server_cannot_edit_profile(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    server = client_for(tenant_a.user("server"))
    res = server.patch(_url(tenant_a.location), {"name": "Hacked"}, format="json")
    assert res.status_code == 403


def test_other_org_cannot_edit_profile(tenant_a, tenant_b, client_for) -> None:  # type: ignore[no-untyped-def]
    other = client_for(tenant_b.user("gm"))
    res = other.patch(_url(tenant_a.location), {"name": "Hacked"}, format="json")
    assert res.status_code in (403, 404)
