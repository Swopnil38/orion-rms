import uuid
from decimal import Decimal

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.tenancy import services as tenancy

from .factories import make_kitchen, stock_up

pytestmark = pytest.mark.django_db


def url(tenant, path: str) -> str:
    return f"/api/v1/locations/{tenant.location.id}/inventory/{path}"


def key() -> dict[str, str]:
    return {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}


def test_ingredient_list_shows_stock(tenant_a, client_for) -> None:
    k = make_kitchen(tenant_a)
    stock_up(tenant_a, k.potato, 1000, 2)
    rows = client_for(tenant_a.user("chef")).get(url(tenant_a, "ingredients")).json()
    potato = next(r for r in rows if r["name"] == "Potato")
    assert Decimal(potato["stock"]["on_hand"]) == 1000
    assert Decimal(potato["stock"]["avg_unit_cost"]) == 2


def test_server_cannot_see_inventory(tenant_a, client_for) -> None:
    assert client_for(tenant_a.user("server")).get(url(tenant_a, "ingredients")).status_code == 403


def test_item_recipe_round_trip_with_plate_cost(tenant_a, client_for) -> None:
    k = make_kitchen(tenant_a)
    stock_up(tenant_a, k.potato, 1000, 2)
    client = client_for(tenant_a.user("chef"))
    r = client.put(
        url(tenant_a, f"items/{k.menu.fries.id}/recipe"),
        {"lines": [{"ingredient_id": str(k.potato.id), "quantity": "150", "yield_factor": "0.75"}]},
        format="json",
    )
    assert r.status_code == 200, r.content
    assert r.json()["plate_cost"]["amount"] == 400  # 150/0.75 × 2¢
    costs = client.get(url(tenant_a, "plate-costs")).json()
    assert {
        "item_id": str(k.menu.fries.id),
        "plate_cost": {"amount": 400, "currency": "USD"},
    } in costs


def test_recipe_cycle_returns_clear_error(tenant_a, client_for) -> None:
    k = make_kitchen(tenant_a)
    client = client_for(tenant_a.user("chef"))
    sauce = client.post(
        url(tenant_a, "ingredients"),
        {"name": "Sauce", "base_unit": "ml", "is_prep": True},
        format="json",
    ).json()
    r = client.put(
        url(tenant_a, f"ingredients/{sauce['id']}/recipe"),
        {"yield_quantity": "100", "lines": [{"ingredient_id": sauce["id"], "quantity": "1"}]},
        format="json",
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "recipe_cycle"
    assert k


def test_receive_requires_idempotency_key_and_replays(tenant_a, client_for) -> None:
    k = make_kitchen(tenant_a)
    client = client_for(tenant_a.user("shift_manager"))
    body = {"lines": [{"ingredient_id": str(k.bun.id), "quantity": "24", "unit_price": 40}]}
    assert client.post(url(tenant_a, "receipts"), body, format="json").status_code == 400
    headers = key()
    first = client.post(url(tenant_a, "receipts"), body, format="json", **headers)
    again = client.post(url(tenant_a, "receipts"), body, format="json", **headers)
    assert first.status_code == 201 and again.json() == first.json()
    detail = client_for(tenant_a.user("chef")).get(url(tenant_a, f"ingredients/{k.bun.id}")).json()
    assert Decimal(detail["stock"]["on_hand"]) == 24


def test_po_flow_and_permissions(tenant_a, client_for) -> None:
    k = make_kitchen(tenant_a)
    body = {
        "supplier_id": str(k.supplier.id),
        "lines": [{"ingredient_id": str(k.bun.id), "quantity": "48", "unit_price": 40}],
    }
    assert (
        client_for(tenant_a.user("shift_manager"))
        .post(url(tenant_a, "purchase-orders"), body, format="json")
        .status_code
        == 403
    )
    chef = client_for(tenant_a.user("chef"))
    po = chef.post(url(tenant_a, "purchase-orders"), body, format="json").json()
    assert po["number"] == 1 and po["status"] == "draft"
    assert chef.post(url(tenant_a, f"purchase-orders/{po['id']}/send")).json()["status"] == "sent"
    assert (
        chef.patch(
            url(tenant_a, f"purchase-orders/{po['id']}"), {"notes": "x"}, format="json"
        ).status_code
        == 409
    )


def test_count_flow_requires_approver(tenant_a, client_for) -> None:
    k = make_kitchen(tenant_a)
    stock_up(tenant_a, k.potato, 1000, 1)
    cook = client_for(tenant_a.user("cook"))
    count = cook.post(url(tenant_a, "counts"), {}, format="json").json()
    r = cook.put(
        url(tenant_a, f"counts/{count['id']}"),
        {"lines": [{"ingredient_id": str(k.potato.id), "counted_quantity": "980"}]},
        format="json",
    )
    assert Decimal(r.json()["lines"][0]["variance"]) == -20
    assert cook.post(url(tenant_a, f"counts/{count['id']}/submit")).status_code == 200
    assert cook.post(url(tenant_a, f"counts/{count['id']}/approve")).status_code == 403
    r = client_for(tenant_a.user("gm")).post(url(tenant_a, f"counts/{count['id']}/approve"))
    assert r.json()["status"] == "approved"


def test_waste_and_prep(tenant_a, client_for) -> None:
    k = make_kitchen(tenant_a)
    stock_up(tenant_a, k.potato, 1000, 1)
    cook = client_for(tenant_a.user("cook"))
    r = cook.post(
        url(tenant_a, "waste"),
        {"item_id": str(k.menu.fries.id), "quantity": "1", "reason": "dropped"},
        format="json",
        **key(),
    )
    assert (
        r.status_code == 201 and r.json()["name"] == "Fries" and r.json()["cost"]["amount"] == 250
    )
    task = cook.post(
        url(tenant_a, "prep-tasks"),
        {"business_day": "2026-10-04", "ingredient_id": str(k.potato.id), "quantity": "500"},
        format="json",
    ).json()
    r = cook.patch(url(tenant_a, f"prep-tasks/{task['id']}"), {"done": True}, format="json")
    assert r.json()["done_at"] is not None
    assert len(cook.get(url(tenant_a, "prep-tasks?day=2026-10-04")).json()) == 1


def test_kds_device_without_a_user_logs_waste_and_checks_off_prep(tenant_a, client_for) -> None:
    """KDS-06 on a device-only KDS session: there is no signed-in user, so none is recorded."""
    k = make_kitchen(tenant_a)
    stock_up(tenant_a, k.potato, 1000, 1)
    issued = tenancy.issue_device_code(
        location=tenant_a.location, kind="kds", actor=tenant_a.user("gm")
    )
    device = APIClient()
    device.cookies[settings.ORION_DEVICE_COOKIE] = tenancy.register_device(
        code=issued.code, name="Grill screen"
    ).token
    r = device.post(
        url(tenant_a, "waste"),
        {"item_id": str(k.menu.fries.id), "quantity": "1", "reason": "dropped"},
        format="json",
        **key(),
    )
    assert r.status_code == 201, r.json()
    chef = client_for(tenant_a.user("chef"))
    task = chef.post(
        url(tenant_a, "prep-tasks"),
        {"business_day": "2026-10-04", "ingredient_id": str(k.potato.id), "quantity": "500"},
        format="json",
    ).json()
    r = device.patch(url(tenant_a, f"prep-tasks/{task['id']}"), {"done": True}, format="json")
    assert r.status_code == 200
    assert r.json()["done_at"] is not None
    # Reading the waste log stays a signed-in inventory permission.
    assert device.get(url(tenant_a, "waste")).status_code in (401, 403)


def test_cross_org_object_ids_are_404(tenant_a, tenant_b, client_for) -> None:
    k = make_kitchen(tenant_a)
    client = client_for(tenant_b.user("owner"))
    for method, path, body in [
        ("get", f"ingredients/{k.potato.id}", None),
        ("put", f"ingredients/{k.potato.id}/stock", {"par_level": "1"}),
        ("get", f"items/{k.menu.fries.id}/recipe", None),
        ("patch", f"suppliers/{k.supplier.id}", {"name": "x"}),
        ("get", f"modifier-options/{k.menu.extras.options.first().id}/adjustments", None),
    ]:
        r = getattr(client, method)(url(tenant_b, path), body, format="json")
        assert r.status_code == 404, (path, r.status_code)
    r = client.post(
        url(tenant_b, "receipts"),
        {"lines": [{"ingredient_id": str(k.potato.id), "quantity": "1", "unit_price": 1}]},
        format="json",
        **key(),
    )
    assert r.status_code == 404


def test_po_pdf_download_permissions_and_isolation(tenant_a, tenant_b, client_for) -> None:
    """INV-04: a PO downloads as the same PDF the supplier is emailed."""
    k = make_kitchen(tenant_a)
    body = {
        "supplier_id": str(k.supplier.id),
        "lines": [{"ingredient_id": str(k.bun.id), "quantity": "48", "unit_price": 40}],
    }
    chef = client_for(tenant_a.user("chef"))
    po = chef.post(url(tenant_a, "purchase-orders"), body, format="json").json()
    path = f"purchase-orders/{po['id']}/pdf"
    r = chef.get(url(tenant_a, path))
    assert r.status_code == 200
    assert r["Content-Type"] == "application/pdf"
    assert r["Content-Disposition"] == 'attachment; filename="PO-1.pdf"'
    assert r.content.startswith(b"%PDF")
    assert client_for(tenant_a.user("server")).get(url(tenant_a, path)).status_code == 403
    assert client_for(tenant_b.user("owner")).get(url(tenant_b, path)).status_code == 404
