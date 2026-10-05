"""Orders API: shapes, permissions (allowed + denied), tenant isolation, replay, J-03 flow."""

import uuid

import pytest

from apps.menu.tests.factories import make_menu, option
from apps.orders.tests.factories import pin_for

pytestmark = pytest.mark.django_db


def url(tenant, path: str = "") -> str:
    return f"/api/v1/locations/{tenant.location.id}/{path}"


def key() -> dict[str, str]:
    return {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}


@pytest.fixture
def menu(tenant_a):
    return make_menu(tenant_a)


def _open(client, tenant, **body):
    r = client.post(url(tenant, "checks"), body, format="json", **key())
    assert r.status_code == 201, r.content
    return r.json()


def test_open_add_send_and_read_check(tenant_a, menu, client_for) -> None:
    client = client_for(tenant_a.user("server"))
    check = _open(client, tenant_a, table_label="5", covers=2)
    assert check["number"] == 1 and check["total"] == {"amount": 0, "currency": "USD"}
    r = client.post(
        url(tenant_a, f"checks/{check['id']}/items"),
        {
            "items": [
                {
                    "item_id": str(menu.burger.id),
                    "seat": 1,
                    "modifiers": [{"option_id": str(option(menu.temp, "Rare").id)}],
                    "allergy": "no sesame",
                },
                {"item_id": str(menu.soda.id), "seat": 2, "quantity": 2},
            ],
            "send": True,
        },
        format="json",
        **key(),
    )
    assert r.status_code == 200, r.content
    body = r.json()
    assert body["subtotal"]["amount"] == 2250
    assert body["tax_total"]["amount"] == 197  # 144.375→144 + 52.5→53 per line
    assert {i["status"] for i in body["items"]} == {"sent"}
    assert body["items"][0]["modifiers"][0]["name"] == "Rare"
    assert body["items"][0]["made_at"] is None  # set when the kitchen bumps it (POS "Ready")
    listing = client.get(url(tenant_a, "checks?mine=true")).json()
    assert [c["id"] for c in listing] == [check["id"]]


def test_replayed_request_returns_same_response(tenant_a, menu, client_for) -> None:
    client = client_for(tenant_a.user("server"))
    headers = key()
    first = client.post(url(tenant_a, "checks"), {"covers": 2}, format="json", **headers)
    second = client.post(url(tenant_a, "checks"), {"covers": 2}, format="json", **headers)
    assert first.json()["id"] == second.json()["id"]
    assert len(client.get(url(tenant_a, "checks")).json()) == 1


def test_missing_idempotency_key_is_rejected(tenant_a, client_for) -> None:
    r = client_for(tenant_a.user("server")).post(url(tenant_a, "checks"), {}, format="json")
    assert r.status_code == 400


def test_cook_cannot_open_checks_host_can_view(tenant_a, client_for) -> None:
    r = client_for(tenant_a.user("cook")).post(url(tenant_a, "checks"), {}, format="json", **key())
    assert r.status_code == 403
    assert client_for(tenant_a.user("host")).get(url(tenant_a, "checks")).status_code == 200
    r = client_for(tenant_a.user("host")).post(url(tenant_a, "checks"), {}, format="json", **key())
    assert r.status_code == 403


def test_86d_item_returns_409(tenant_a, menu, client_for) -> None:
    from apps.menu import services as menu_services

    client = client_for(tenant_a.user("server"))
    check = _open(client, tenant_a)
    menu_services.set_86(item=menu.fries, location=tenant_a.location, is_86d=True)
    r = client.post(
        url(tenant_a, f"checks/{check['id']}/items"),
        {"items": [{"item_id": str(menu.fries.id)}]},
        format="json",
        **key(),
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "item_86d"


def test_j03_void_with_manager_pin_over_api(tenant_a, menu, client_for) -> None:
    client = client_for(tenant_a.user("server"))
    check = _open(client, tenant_a)
    body = client.post(
        url(tenant_a, f"checks/{check['id']}/items"),
        {"items": [{"item_id": str(menu.soda.id)}], "send": True},
        format="json",
        **key(),
    ).json()
    item_id = body["items"][0]["id"]
    void_url = url(tenant_a, f"checks/{check['id']}/items/{item_id}/void")
    r = client.post(void_url, {"reason": "Spilled"}, format="json", **key())
    assert r.status_code == 403 and r.json()["error"]["code"] == "approval_required"
    r = client.post(
        url(tenant_a, "approvals"),
        {"pin": pin_for("server"), "action": "orders.void_sent_item"},
        format="json",
    )
    assert r.status_code == 403  # a server cannot approve their own void
    approval = client.post(
        url(tenant_a, "approvals"),
        {"pin": pin_for("shift_manager"), "action": "orders.void_sent_item"},
        format="json",
    ).json()
    r = client.post(
        void_url,
        {"reason": "Spilled", "approval_token": approval["token"], "was_made": True},
        format="json",
        **key(),
    )
    assert r.status_code == 200, r.content
    assert r.json()["total"]["amount"] == 0
    assert r.json()["items"][0]["status"] == "voided"


def test_close_requires_full_payment_over_api(tenant_a, menu, client_for) -> None:
    client = client_for(tenant_a.user("server"))
    check = _open(client, tenant_a)
    client.post(
        url(tenant_a, f"checks/{check['id']}/items"),
        {"items": [{"item_id": str(menu.soda.id)}], "send": True},
        format="json",
        **key(),
    )
    r = client.post(
        url(tenant_a, f"checks/{check['id']}/actions"), {"action": "close"}, format="json", **key()
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "balance_due"


def test_courses_discounts_transfer_merge_and_server(tenant_a, menu, client_for) -> None:
    gm = client_for(tenant_a.user("gm"))
    a = _open(gm, tenant_a)
    b = _open(gm, tenant_a)
    body = gm.post(
        url(tenant_a, f"checks/{a['id']}/items"),
        {"items": [{"item_id": str(menu.fries.id)}, {"item_id": str(menu.soda.id)}]},
        format="json",
        **key(),
    ).json()
    r = gm.post(
        url(tenant_a, f"checks/{a['id']}/courses"),
        {"course": "starter", "action": "hold"},
        format="json",
        **key(),
    )
    assert {i["name"]: i["status"] for i in r.json()["items"]}["Fries"] == "held"
    r = gm.post(
        url(tenant_a, f"checks/{a['id']}/discounts"),
        {"kind": "percent", "value": 5000, "reason": "Regular"},
        format="json",
        **key(),
    )
    assert r.status_code == 200 and r.json()["discount_total"]["amount"] == 448  # 297.5+150
    applied = r.json()["discounts"][0]["id"]
    r = gm.delete(url(tenant_a, f"checks/{a['id']}/discounts/{applied}"), **key())
    assert r.json()["discount_total"]["amount"] == 0
    soda = next(i for i in body["items"] if i["name"] == "Soda")
    r = gm.post(
        url(tenant_a, f"checks/{a['id']}/transfer"),
        {"target_check_id": b["id"], "item_ids": [soda["id"]]},
        format="json",
        **key(),
    )
    assert r.status_code == 200 and len(r.json()["items"]) == 1
    r = gm.post(
        url(tenant_a, f"checks/{a['id']}/merge"),
        {"other_check_id": b["id"]},
        format="json",
        **key(),
    )
    assert r.status_code == 200 and len(r.json()["items"]) == 2
    r = gm.post(
        url(tenant_a, f"checks/{a['id']}/server"),
        {"server_id": tenant_a.user("server").pk},
        format="json",
        **key(),
    )
    assert r.json()["server_id"] == tenant_a.user("server").pk


def test_other_org_cannot_reach_a_real_check(tenant_a, tenant_b, menu, client_for) -> None:
    check = _open(client_for(tenant_a.user("server")), tenant_a)
    intruder = client_for(tenant_b.user("owner"))
    # Their own location, our check id.
    assert intruder.get(url(tenant_b, f"checks/{check['id']}")).status_code == 404
    r = intruder.post(
        url(tenant_b, f"checks/{check['id']}/actions"), {"action": "print"}, format="json", **key()
    )
    assert r.status_code == 404
    # Our location.
    assert intruder.get(url(tenant_a, f"checks/{check['id']}")).status_code == 404


def test_cannot_merge_check_from_another_org(tenant_a, tenant_b, menu, client_for) -> None:
    theirs = _open(client_for(tenant_b.user("server")), tenant_b)
    ours = _open(client_for(tenant_a.user("gm")), tenant_a)
    r = client_for(tenant_a.user("gm")).post(
        url(tenant_a, f"checks/{ours['id']}/merge"),
        {"other_check_id": theirs["id"]},
        format="json",
        **key(),
    )
    assert r.status_code == 404


def test_settings_discounts_and_reason_codes(tenant_a, client_for) -> None:
    gm = client_for(tenant_a.user("gm"))
    r = gm.put(
        url(tenant_a, "orders/settings"),
        {"auto_gratuity_party_size": 8, "tip_presets_bp": [1800, 2000, 2200]},
        format="json",
    )
    assert r.status_code == 200 and r.json()["auto_gratuity_party_size"] == 8
    assert (
        client_for(tenant_a.user("server"))
        .put(url(tenant_a, "orders/settings"), {"auto_gratuity_party_size": 1}, format="json")
        .status_code
        == 403
    )
    r = gm.post(
        url(tenant_a, "discounts"),
        {"name": "Happy hour", "kind": "percent", "value": 2000},
        format="json",
    )
    assert r.status_code == 201
    r = gm.put(
        url(tenant_a, f"discounts/{r.json()['id']}"),
        {"name": "Happy hour", "kind": "percent", "value": 2500, "requires_approval": True},
        format="json",
    )
    assert r.json()["value"] == 2500
    r = gm.post(url(tenant_a, "reason-codes"), {"kind": "void", "label": "Spilled"}, format="json")
    assert r.status_code == 201
    rows = client_for(tenant_a.user("server")).get(url(tenant_a, "reason-codes?kind=void")).json()
    assert [row["label"] for row in rows] == ["Spilled"]


def test_open_checks_list_query_budget(
    tenant_a, menu, client_for, django_assert_max_num_queries
) -> None:
    client = client_for(tenant_a.user("server"))
    for _ in range(5):
        check = _open(client, tenant_a)
        client.post(
            url(tenant_a, f"checks/{check['id']}/items"),
            {"items": [{"item_id": str(menu.soda.id)}]},
            format="json",
            **key(),
        )
    with django_assert_max_num_queries(12):
        assert len(client.get(url(tenant_a, "checks")).json()) == 5
