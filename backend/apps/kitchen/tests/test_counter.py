"""J-02: the expo "call the number" list for counter orders (ready, collected)."""

from __future__ import annotations

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.core import errors
from apps.kitchen import selectors, services
from apps.kitchen.models import Ticket, TicketItem
from apps.menu.tests.factories import make_menu
from apps.orders import services as orders
from apps.tenancy import services as tenancy

from .factories import make_stations

pytestmark = pytest.mark.django_db


@pytest.fixture
def menu(tenant_a):
    return make_menu(tenant_a)


def counter_order(tenant, capture, *lines):
    """Pay and close a counter check: the items are sent on close, so tickets appear."""
    cashier = tenant.user("cashier")
    with capture(execute=True):
        check = orders.open_check(location=tenant.location, actor=cashier, mode="counter")
        check = orders.add_items(check=check, items=list(lines), actor=cashier)
        orders.apply_payment(check=check, amount=check.total)
        return orders.close_check(check=check, actor=cashier)


def bump_station(station, *, actor=None):
    for ticket in selectors.station_board(station):
        services.bump_ticket(ticket=ticket, actor=actor)


def url(tenant, path):
    return f"/api/v1/locations/{tenant.location.id}/kitchen/{path}"


def test_counter_order_is_preparing_then_ready_when_every_station_bumped(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a)
    check = counter_order(
        tenant_a,
        django_capture_on_commit_callbacks,
        {"item_id": menu.fries.id},
        {"item_id": menu.soda.id},
    )
    preparing, ready = selectors.counter_orders(tenant_a.location)
    assert [o.number for o in preparing] == [check.number]
    assert ready == []
    # The order lists each item once even though expo sees a copy of the whole ticket.
    assert sorted(i.name for i in preparing[0].items) == ["Fries", "Soda"]

    bump_station(st["fry"])
    bump_station(st["bar"])
    preparing, ready = selectors.counter_orders(tenant_a.location)
    assert [o.number for o in preparing] == [check.number]  # expo has not checked it yet

    bump_station(st["expo"])
    preparing, ready = selectors.counter_orders(tenant_a.location)
    assert preparing == []
    assert [o.number for o in ready] == [check.number]
    assert ready[0].ready_at is not None


def test_table_checks_never_appear_in_counter_orders(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    make_stations(tenant_a)
    server = tenant_a.user("server")
    with django_capture_on_commit_callbacks(execute=True):
        check = orders.open_check(location=tenant_a.location, actor=server, table_label="4")
        check = orders.add_items(check=check, items=[{"item_id": menu.fries.id}], actor=server)
        orders.send_items(check=check, actor=server)
    assert Ticket.objects.exists()
    assert selectors.counter_orders(tenant_a.location) == ([], [])


def test_collect_removes_the_order_and_is_idempotent(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a, expo=False)
    check = counter_order(tenant_a, django_capture_on_commit_callbacks, {"item_id": menu.fries.id})
    bump_station(st["fry"])
    assert services.collect_order(location=tenant_a.location, check_id=check.id) == 1
    assert selectors.counter_orders(tenant_a.location) == ([], [])
    # A second tap (or a replayed request) changes nothing and does not fail.
    assert services.collect_order(location=tenant_a.location, check_id=check.id) == 0


def test_collect_needs_a_ready_order(tenant_a, menu, django_capture_on_commit_callbacks) -> None:
    make_stations(tenant_a, expo=False)
    check = counter_order(tenant_a, django_capture_on_commit_callbacks, {"item_id": menu.fries.id})
    with pytest.raises(errors.BusinessRuleViolation) as exc:
        services.collect_order(location=tenant_a.location, check_id=check.id)
    assert exc.value.code == "order_not_ready"
    assert not Ticket.objects.filter(collected_at__isnull=False).exists()


def test_collect_unknown_or_table_order_is_not_found(
    tenant_a, tenant_b, menu, django_capture_on_commit_callbacks
) -> None:
    make_stations(tenant_a, expo=False)
    check = counter_order(tenant_a, django_capture_on_commit_callbacks, {"item_id": menu.fries.id})
    with pytest.raises(errors.NotFound):
        services.collect_order(location=tenant_b.location, check_id=check.id)


def test_recalled_ticket_returns_to_preparing(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a, expo=False)
    check = counter_order(tenant_a, django_capture_on_commit_callbacks, {"item_id": menu.fries.id})
    bump_station(st["fry"])
    services.collect_order(location=tenant_a.location, check_id=check.id)
    services.recall_last(station=st["fry"])
    preparing, ready = selectors.counter_orders(tenant_a.location)
    assert [o.number for o in preparing] == [check.number]
    assert ready == []


def test_voided_items_do_not_appear(tenant_a, menu, django_capture_on_commit_callbacks) -> None:
    make_stations(tenant_a, expo=False)
    counter_order(
        tenant_a,
        django_capture_on_commit_callbacks,
        {"item_id": menu.fries.id},
        {"item_id": menu.soda.id},
    )
    soda = TicketItem.objects.get(name="Soda")
    services.void_items(location=tenant_a.location, order_item_ids=[soda.order_item_id])
    preparing, _ = selectors.counter_orders(tenant_a.location)
    assert [i.name for i in preparing[0].items] == ["Fries"]


# --- API: permissions and tenant isolation -----------------------------------------------------


def test_counter_orders_api_shape_and_permissions(
    tenant_a, menu, django_capture_on_commit_callbacks, client_for
) -> None:
    st = make_stations(tenant_a, expo=False)
    check = counter_order(tenant_a, django_capture_on_commit_callbacks, {"item_id": menu.fries.id})
    bump_station(st["fry"])

    cook = client_for(tenant_a.user("cook"))
    body = cook.get(url(tenant_a, "counter-orders")).json()
    assert [o["number"] for o in body["ready"]] == [check.number]
    assert body["ready"][0]["items"] == [{"name": "Fries", "quantity": 1}]
    assert body["preparing"] == []

    # A server can look (kitchen.view) but not collect (kitchen.bump); a host can do neither.
    collect = f"counter-orders/{check.id}/collect"
    server = client_for(tenant_a.user("server"))
    assert server.get(url(tenant_a, "counter-orders")).status_code == 200
    assert server.post(url(tenant_a, collect)).status_code == 403
    host = client_for(tenant_a.user("host"))
    assert host.get(url(tenant_a, "counter-orders")).status_code == 403
    done = cook.post(url(tenant_a, collect))
    assert done.status_code == 200
    assert done.json()["ready"] == []
    assert cook.post(url(tenant_a, collect)).status_code == 200  # replay is fine


def test_collect_not_ready_returns_the_error_shape(
    tenant_a, menu, django_capture_on_commit_callbacks, client_for
) -> None:
    make_stations(tenant_a, expo=False)
    check = counter_order(tenant_a, django_capture_on_commit_callbacks, {"item_id": menu.fries.id})
    r = client_for(tenant_a.user("cook")).post(url(tenant_a, f"counter-orders/{check.id}/collect"))
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "order_not_ready"


def test_counter_orders_are_tenant_isolated(
    tenant_a, tenant_b, menu, django_capture_on_commit_callbacks, client_for
) -> None:
    st = make_stations(tenant_a, expo=False)
    check = counter_order(tenant_a, django_capture_on_commit_callbacks, {"item_id": menu.fries.id})
    bump_station(st["fry"])
    other = client_for(tenant_b.user("owner"))
    assert other.get(url(tenant_a, "counter-orders")).status_code == 404
    assert other.post(url(tenant_a, f"counter-orders/{check.id}/collect")).status_code == 404
    # Org B's own list is empty and cannot collect org A's order through its own location.
    assert other.get(url(tenant_b, "counter-orders")).json()["ready"] == []
    r = other.post(url(tenant_b, f"counter-orders/{check.id}/collect"))
    assert r.status_code == 404
    assert Ticket.objects.get().collected_at is None


def test_kds_device_without_a_user_can_list_and_collect(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a, expo=False)
    check = counter_order(tenant_a, django_capture_on_commit_callbacks, {"item_id": menu.fries.id})
    bump_station(st["fry"])
    issued = tenancy.issue_device_code(
        location=tenant_a.location, kind="kds", actor=tenant_a.user("gm")
    )
    registered = tenancy.register_device(code=issued.code, name="Expo screen")
    device = APIClient()
    device.cookies[settings.ORION_DEVICE_COOKIE] = registered.token
    assert len(device.get(url(tenant_a, "counter-orders")).json()["ready"]) == 1
    assert device.post(url(tenant_a, f"counter-orders/{check.id}/collect")).status_code == 200
