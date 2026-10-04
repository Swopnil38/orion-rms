"""PLT-05: the audit log is readable by owners/GMs, filterable, and has no write API."""

from __future__ import annotations

import pytest

from apps.audit import services

pytestmark = pytest.mark.django_db


def url(tenant):  # type: ignore[no-untyped-def]
    return f"/api/v1/locations/{tenant.location.id}/audit"


def _log(tenant, action, **kw):  # type: ignore[no-untyped-def]
    return services.record(
        organization_id=tenant.org.id,
        location_id=tenant.location.id,
        action=action,
        object_type="check",
        object_id="1",
        actor_id=tenant.user("gm").pk,
        **kw,
    )


def test_plt05_gm_reads_log_and_filters(tenant_a, client_for) -> None:
    _log(tenant_a, "orders.item_voided", before={"qty": 1}, after={"qty": 0}, reason="Wrong item")
    _log(tenant_a, "payments.refunded")
    gm = client_for(tenant_a.user("gm"))
    body = gm.get(url(tenant_a)).json()
    assert [r["action"] for r in body["results"][:2]] == ["payments.refunded", "orders.item_voided"]
    voided = gm.get(url(tenant_a), {"action": "orders."}).json()["results"]
    assert len(voided) == 1 and voided[0]["reason"] == "Wrong item"
    assert voided[0]["before"] == {"qty": 1} and voided[0]["actor_name"]
    assert "next" in body


def test_plt05_denied_for_non_managers(tenant_a, client_for) -> None:
    for role in ("shift_manager", "server", "cook"):
        assert client_for(tenant_a.user(role)).get(url(tenant_a)).status_code == 403


def test_plt05_no_write_methods(tenant_a, client_for) -> None:
    owner = client_for(tenant_a.user("owner"))
    for method in ("post", "put", "patch", "delete"):
        assert getattr(owner, method)(url(tenant_a), {}, format="json").status_code in (403, 405)


def test_plt05_other_org_entries_never_leak(tenant_a, tenant_b, client_for) -> None:
    _log(tenant_b, "orders.item_voided")
    rows = client_for(tenant_a.user("gm")).get(url(tenant_a)).json()["results"]
    assert all(r["action"] != "orders.item_voided" for r in rows)


def test_plt05_bad_filter_is_400(tenant_a, client_for) -> None:
    r = client_for(tenant_a.user("gm")).get(url(tenant_a), {"since": "yesterday"})
    assert r.status_code == 400
