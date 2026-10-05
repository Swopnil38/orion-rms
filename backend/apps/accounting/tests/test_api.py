"""FIN-06 / INT-08 API: permissions, isolation, the sync flow end to end."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from freezegun import freeze_time

from apps.accounting.models import JournalSync

from .factories import DAY, LATER, MAPPING, NOW, connect_and_map, sell_day

pytestmark = pytest.mark.django_db


def base(tenant) -> str:  # type: ignore[no-untyped-def]
    return f"/api/v1/locations/{tenant.location.id}/accounting"


def idem() -> dict[str, str]:
    return {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}


def test_int08_owner_connects_through_oauth_and_maps_accounts(tenant_a, client_for) -> None:
    c = client_for(tenant_a.user("owner"))
    assert c.get(base(tenant_a) + "/connection").json()["connected"] is False
    auth = c.get(base(tenant_a) + "/authorize-url", {"provider": "qbo"}).json()
    assert auth["state"] in auth["url"]
    bad = c.post(
        base(tenant_a) + "/connection",
        {"provider": "qbo", "code": "fake-code", "state": "forged"},
        format="json",
    )
    assert bad.status_code == 400
    ok = c.post(
        base(tenant_a) + "/connection",
        {"provider": "qbo", "code": "fake-code", "state": auth["state"], "tenant_id": "r1"},
        format="json",
    )
    assert ok.status_code == 200 and ok.json()["connected"] is True
    body = ok.json()
    assert "token" not in str(body).lower() or "needs_reauth" in body  # no token material
    assert {"access_token", "refresh_token"}.isdisjoint(body)

    chart = c.get(base(tenant_a) + "/accounts").json()
    assert {
        "id": "2100",
        "code": "2100",
        "name": "Sales tax payable",
        "type": "OtherCurrentLiability",
    } in chart
    put = c.put(
        base(tenant_a) + "/mapping",
        {"entries": [{"key": "tax", "account_id": "2100"}]},
        format="json",
    )
    rows = {r["key"]: r for r in put.json()}
    assert put.status_code == 200 and rows["tax"]["account_name"] == "Sales tax payable"
    assert rows["tender:card"]["account_id"] == ""
    bad_map = c.put(
        base(tenant_a) + "/mapping",
        {"entries": [{"key": "tax", "account_id": "nope"}]},
        format="json",
    )
    assert bad_map.status_code == 400
    assert c.delete(base(tenant_a) + "/connection").status_code == 204
    assert c.get(base(tenant_a) + "/connection").json()["connected"] is False


def test_int08_menu_categories_are_mappable_keys(tenant_a, menu, client_for) -> None:
    rows = client_for(tenant_a.user("owner")).get(base(tenant_a) + "/mapping").json()
    keys = [r["key"] for r in rows]
    assert "sales:Mains" in keys and "sales:*" in keys and "tender:house" in keys


@pytest.mark.parametrize(
    ("role", "method", "path", "allowed"),
    [
        ("gm", "get", "/connection", True),
        ("gm", "post", "/connection", False),
        ("gm", "delete", "/connection", False),
        ("gm", "put", "/mapping", False),
        ("gm", "get", "/authorize-url", False),
        ("gm", "get", "/mapping", True),
        ("gm", "get", "/journal-preview", True),
        ("gm", "get", "/reconciliation", True),
        ("gm", "get", "/syncs", True),
        ("gm", "post", "/syncs", True),
        ("shift_manager", "get", "/mapping", False),
        ("shift_manager", "get", "/journal-preview", False),
        ("shift_manager", "get", "/reconciliation", False),
        ("shift_manager", "post", "/syncs", False),
        ("chef", "get", "/syncs", False),
        ("server", "get", "/connection", False),
        ("cashier", "get", "/reconciliation", False),
    ],
)
def test_int08_permissions_by_role(tenant_a, client_for, role, method, path, allowed) -> None:
    response = getattr(client_for(tenant_a.user(role)), method)(
        base(tenant_a) + path, {}, format="json", **idem()
    )
    assert (response.status_code != 403) is allowed, response.content


def test_fin06_preview_sync_log_retry_and_reconciliation_flow(tenant_a, menu, client_for) -> None:
    with freeze_time(NOW):
        sell_day(tenant_a, menu)
    connect_and_map(tenant_a)
    with freeze_time(LATER):
        c = client_for(tenant_a.user("gm"))
        preview = c.get(base(tenant_a) + "/journal-preview", {"business_day": DAY}).json()
        assert preview["debit_total"] == preview["credit_total"] > 0
        assert preview["unmapped_keys"] == []
        by_key = {ln["key"]: ln for ln in preview["lines"]}
        assert by_key["tax"]["account_name"] == "Sales tax payable"
        assert preview["summary"]["tips"] == 380

        too_soon = c.post(
            base(tenant_a) + "/syncs", {"business_day": "2026-10-06"}, format="json", **idem()
        )
        assert too_soon.status_code == 400

        key = idem()
        made = c.post(base(tenant_a) + "/syncs", {"business_day": DAY}, format="json", **key)
        assert made.status_code == 200 and made.json()["status"] == "synced"
        replay = c.post(base(tenant_a) + "/syncs", {"business_day": DAY}, format="json", **key)
        assert replay.headers.get("Idempotent-Replayed") == "true"
        # A fresh key for the same day does not push twice either.
        third = c.post(base(tenant_a) + "/syncs", {"business_day": DAY}, format="json", **idem())
        assert third.json()["id"] == made.json()["id"]
        assert JournalSync.objects.count() == 1

        listing = c.get(base(tenant_a) + "/syncs").json()
        assert [x["external_id"] for x in listing] == ["JE-1"]
        detail = c.get(base(tenant_a) + f"/syncs/{made.json()['id']}").json()
        assert detail["log"][0]["ok"] is True and len(detail["lines"]) == 5
        assert (
            c.post(
                base(tenant_a) + f"/syncs/{made.json()['id']}/retry", {}, format="json", **idem()
            ).status_code
            == 409
        )

        recon = c.get(base(tenant_a) + "/reconciliation", {"start": DAY, "end": DAY}).json()
        assert recon[0]["status"] == "synced" and recon[0]["matched"] is True
        assert recon[0]["orion"]["net_sales"] == recon[0]["synced"]["net_sales"]
        assert (
            c.get(
                base(tenant_a) + "/reconciliation", {"start": DAY, "end": "2026-12-31"}
            ).status_code
            == 400
        )


def test_fin06_unconnected_org_gets_a_clear_error(tenant_a, client_for) -> None:
    with freeze_time(LATER):
        r = client_for(tenant_a.user("gm")).post(
            base(tenant_a) + "/syncs", {"business_day": DAY}, format="json", **idem()
        )
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_connected"


def test_fin06_other_orgs_sync_and_mapping_are_invisible(
    tenant_a, tenant_b, menu, client_for
) -> None:
    with freeze_time(NOW):
        sell_day(tenant_a, menu)
    connect_and_map(tenant_a)
    with freeze_time(LATER):
        sync = (
            client_for(tenant_a.user("owner"))
            .post(base(tenant_a) + "/syncs", {"business_day": DAY}, format="json", **idem())
            .json()
        )
        other = client_for(tenant_b.user("owner"))
        assert other.get(base(tenant_b) + "/syncs").json() == []
        assert other.get(base(tenant_b) + f"/syncs/{sync['id']}").status_code == 404
        assert (
            other.post(
                base(tenant_b) + f"/syncs/{sync['id']}/retry", {}, format="json", **idem()
            ).status_code
            == 404
        )
        assert other.get(base(tenant_b) + "/connection").json()["connected"] is False
        assert all(r["account_id"] == "" for r in other.get(base(tenant_b) + "/mapping").json())
    assert MAPPING and date.fromisoformat(DAY)
