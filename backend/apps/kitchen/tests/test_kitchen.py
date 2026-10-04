"""KDS-01..05 acceptance criteria."""

from __future__ import annotations

import time
from datetime import timedelta

import pytest
from django.conf import settings
from django.utils import timezone
from freezegun import freeze_time

from apps.core import errors
from apps.core.events import _dispatch
from apps.floor import services as floor
from apps.floor.models import Seating
from apps.floor.tests.factories import make_floor
from apps.kitchen import selectors, services
from apps.kitchen.models import Ticket, TicketItem, TicketStatus
from apps.menu.tests.factories import make_menu, option
from apps.orders import services as orders
from apps.orders.events import OrderItemsSent
from apps.orders.models import OrderItem
from apps.tenancy import services as tenancy

from .factories import make_stations

pytestmark = pytest.mark.django_db


@pytest.fixture
def menu(tenant_a):
    return make_menu(tenant_a)


def send(tenant, menu, capture, *lines, **kwargs):
    server = tenant.user("server")
    with capture(execute=True):
        check = orders.open_check(location=tenant.location, actor=server, **kwargs)
        check = orders.add_items(check=check, items=list(lines), actor=server)
        check = orders.send_items(check=check, actor=server)
    return check


def burger(menu, **extra):
    return {
        "item_id": menu.burger.id,
        "modifiers": [{"option_id": str(option(menu.temp, "Medium rare").id)}],
        **extra,
    }


def test_kds01_items_route_to_stations_and_expo_sees_all(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a)
    send(
        tenant_a,
        menu,
        django_capture_on_commit_callbacks,
        burger(menu, seat=1),
        {"item_id": menu.fries.id, "seat": 2},
        {"item_id": menu.soda.id, "seat": 2},
        table_label="12",
    )
    names = {
        k: [i.name for t in selectors.station_board(s) for i in t.items.all()]
        for k, s in st.items()
    }
    assert names["grill"] == ["Burger"]
    assert names["fry"] == ["Fries"]
    assert names["bar"] == ["Soda"]
    assert sorted(names["expo"]) == ["Burger", "Fries", "Soda"]


def test_kds01_item_without_a_station_goes_to_expo(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    expo = services.save_station(location=tenant_a.location, data={"name": "Expo", "is_expo": True})
    services.save_station(location=tenant_a.location, data={"name": "Bar", "routes": ["bar"]})
    send(tenant_a, menu, django_capture_on_commit_callbacks, {"item_id": menu.fries.id})
    assert [i.name for t in selectors.station_board(expo) for i in t.items.all()] == ["Fries"]


def test_kds02_ticket_exists_as_soon_as_send_commits(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a, expo=False)
    started = time.monotonic()
    check = send(
        tenant_a,
        menu,
        django_capture_on_commit_callbacks,
        burger(menu, seat=3, allergy="sesame", notes="no bun"),
        table_label="12",
    )
    assert time.monotonic() - started < 1.0
    (ticket,) = selectors.station_board(st["grill"])
    assert (ticket.check_number, ticket.table_label, ticket.server_name) == (
        check.number,
        "12",
        "server",
    )
    item = ticket.items.get()
    assert item.modifiers == ["Medium rare"] and item.seat == 3
    assert item.allergy == "sesame" and item.notes == "no bun"


def test_kds02_board_orders_by_fire_time_and_replays_create_nothing(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a, expo=False)
    with freeze_time(timezone.now() - timedelta(minutes=5)):
        first = send(tenant_a, menu, django_capture_on_commit_callbacks, {"item_id": menu.fries.id})
    send(tenant_a, menu, django_capture_on_commit_callbacks, {"item_id": menu.fries.id})
    board = selectors.station_board(st["fry"])
    assert board[0].check_ref_id == first.id
    item_id = OrderItem.objects.filter(check_ref=first).values_list("id", flat=True)[0]
    event = OrderItemsSent(
        organization_id=tenant_a.org.id,
        location_id=tenant_a.location.id,
        check_id=first.id,
        item_ids=(item_id,),
        event_id=board[0].batch_id,
    )
    _dispatch(event)
    assert Ticket.objects.filter(station=st["fry"]).count() == 2


def test_kds03_aging_colours_with_station_thresholds(tenant_a) -> None:
    station = services.save_station(
        location=tenant_a.location,
        data={
            "name": "Pastry",
            "routes": ["pastry"],
            "amber_after": 60,
            "orange_after": 120,
            "red_after": 180,
        },
    )
    now = timezone.now()
    ticket = Ticket(fired_at=now)
    assert [
        selectors.aging(station, ticket, now=now + timedelta(seconds=s)) for s in (0, 60, 130, 200)
    ] == ["green", "amber", "orange", "red"]
    with pytest.raises(errors.ValidationError):
        services.save_station(
            location=tenant_a.location,
            station=station,
            data={"amber_after": 300, "orange_after": 200},
        )


def test_kds04_allergy_must_be_acknowledged_before_bump(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a, expo=False)
    send(tenant_a, menu, django_capture_on_commit_callbacks, burger(menu, allergy="peanut"))
    (ticket,) = selectors.station_board(st["grill"])
    item = ticket.items.get()
    with pytest.raises(errors.BusinessRuleViolation) as exc:
        services.bump_item(item=item)
    assert exc.value.code == "allergy_not_acknowledged"
    with pytest.raises(errors.BusinessRuleViolation):
        services.bump_ticket(ticket=ticket)
    services.acknowledge_allergy(item=item, actor=tenant_a.user("cook"))
    ticket = services.bump_ticket(ticket=ticket)
    assert ticket.status == TicketStatus.DONE


def test_kds05_bump_recall_and_all_day(tenant_a, menu, django_capture_on_commit_callbacks) -> None:
    st = make_stations(tenant_a, expo=False)
    send(
        tenant_a,
        menu,
        django_capture_on_commit_callbacks,
        {"item_id": menu.fries.id, "quantity": 2},
    )
    send(tenant_a, menu, django_capture_on_commit_callbacks, {"item_id": menu.fries.id})
    assert [(r.name, r.quantity) for r in selectors.all_day(st["fry"])] == [("Fries", 3)]
    first, second = selectors.station_board(st["fry"])
    services.bump_item(item=first.items.get())
    assert [(r.name, r.quantity) for r in selectors.all_day(st["fry"])] == [("Fries", 1)]
    assert selectors.station_board(st["fry"]) == [second]
    recalled = services.recall_last(station=st["fry"])
    assert recalled.id == first.id and recalled.status == TicketStatus.IN_PROGRESS
    assert len(selectors.station_board(st["fry"])) == 2
    services.bump_ticket(ticket=second)
    services.bump_ticket(ticket=recalled)
    assert selectors.all_day(st["fry"]) == []


def test_finishing_all_stations_marks_made_and_mains_out(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a, expo=False)
    _, tables = make_floor(tenant_a)
    seating = floor.seat(location=tenant_a.location, table_ids=[tables["1"].id], covers=2)
    check = send(
        tenant_a,
        menu,
        django_capture_on_commit_callbacks,
        burger(menu),
        {"item_id": menu.fries.id},
        seating_id=seating.id,
    )
    with django_capture_on_commit_callbacks(execute=True):
        services.bump_ticket(ticket=selectors.station_board(st["grill"])[0])
    assert Seating.objects.get(pk=seating.id).status == "ordered"
    with django_capture_on_commit_callbacks(execute=True):
        services.bump_ticket(ticket=selectors.station_board(st["fry"])[0])
    assert all(i.made_at for i in OrderItem.objects.filter(check_ref=check))
    assert Seating.objects.get(pk=seating.id).status == "mains_out"


def test_expo_bump_sets_mains_out_and_shows_ready(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a)
    _, tables = make_floor(tenant_a)
    seating = floor.seat(location=tenant_a.location, table_ids=[tables["2"].id], covers=2)
    send(tenant_a, menu, django_capture_on_commit_callbacks, burger(menu), seating_id=seating.id)
    services.bump_ticket(ticket=selectors.station_board(st["grill"])[0])
    (expo_ticket,) = selectors.station_board(st["expo"])
    ready = selectors.ready_order_items(
        tenant_a.location, [i.order_item_id for i in expo_ticket.items.all()]
    )
    assert len(ready) == 1
    assert Seating.objects.get(pk=seating.id).status == "ordered"  # expo decides mains out
    services.bump_ticket(ticket=expo_ticket)
    assert Seating.objects.get(pk=seating.id).status == "mains_out"


def test_void_after_send_strikes_ticket_item(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a, expo=False)
    check = send(
        tenant_a, menu, django_capture_on_commit_callbacks, {"item_id": menu.fries.id}, burger(menu)
    )
    fries = check.items.get(name="Fries")
    with django_capture_on_commit_callbacks(execute=True):
        orders.void_item(item=fries, actor=tenant_a.user("gm"), reason="Changed mind")
    (ticket,) = Ticket.objects.filter(station=st["fry"])
    assert ticket.items.get().status == "voided"
    assert ticket.status == TicketStatus.DONE
    assert selectors.station_board(st["fry"]) == []


# --- API ---------------------------------------------------------------------------------------


def url(tenant, path: str) -> str:
    return f"/api/v1/locations/{tenant.location.id}/kitchen/{path}"


def test_board_api_and_bump(tenant_a, menu, client_for, django_capture_on_commit_callbacks) -> None:
    st = make_stations(tenant_a)
    send(tenant_a, menu, django_capture_on_commit_callbacks, burger(menu, allergy="milk"))
    cook = client_for(tenant_a.user("cook"))
    board = cook.get(url(tenant_a, f"stations/{st['grill'].id}/board")).json()
    (ticket,) = board["tickets"]
    assert ticket["aging"] == "green" and ticket["items"][0]["allergy_acknowledged"] is False
    item_id = ticket["items"][0]["id"]
    r = cook.post(url(tenant_a, f"ticket-items/{item_id}/bump"))
    assert r.status_code == 422
    assert (
        cook.post(url(tenant_a, f"ticket-items/{item_id}/acknowledge-allergy")).status_code == 200
    )
    r = cook.post(url(tenant_a, f"tickets/{ticket['id']}/bump"))
    assert r.status_code == 200 and r.json()["status"] == "done"
    expo = cook.get(url(tenant_a, f"stations/{st['expo'].id}/board")).json()
    assert expo["tickets"][0]["items"][0]["ready"] is True
    r = cook.post(url(tenant_a, f"stations/{st['grill'].id}/recall"))
    assert r.status_code == 200 and r.json()["status"] == "in_progress"
    all_day = cook.get(url(tenant_a, f"stations/{st['grill'].id}/all-day")).json()
    assert all_day == [{"name": "Burger", "quantity": 1}]


def test_kitchen_permissions(
    tenant_a, menu, client_for, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a, expo=False)
    send(tenant_a, menu, django_capture_on_commit_callbacks, {"item_id": menu.fries.id})
    ticket = Ticket.objects.get()
    assert client_for(tenant_a.user("host")).get(url(tenant_a, "stations")).status_code == 403
    server = client_for(tenant_a.user("server"))
    assert server.get(url(tenant_a, f"stations/{st['fry'].id}/board")).status_code == 200
    assert server.post(url(tenant_a, f"tickets/{ticket.id}/bump")).status_code == 403
    r = client_for(tenant_a.user("cook")).post(
        url(tenant_a, "stations"), {"name": "X"}, format="json"
    )
    assert r.status_code == 403
    r = client_for(tenant_a.user("chef")).post(
        url(tenant_a, "stations"), {"name": "Sauté", "routes": ["saute"]}, format="json"
    )
    assert r.status_code == 201


def test_other_org_cannot_bump_real_ticket(
    tenant_a, tenant_b, menu, client_for, django_capture_on_commit_callbacks
) -> None:
    make_stations(tenant_a, expo=False)
    send(tenant_a, menu, django_capture_on_commit_callbacks, {"item_id": menu.fries.id})
    ticket = Ticket.objects.get()
    intruder = client_for(tenant_b.user("owner"))
    assert (
        intruder.post(
            f"/api/v1/locations/{tenant_b.location.id}/kitchen/tickets/{ticket.id}/bump"
        ).status_code
        == 404
    )
    item = TicketItem.objects.get()
    r = intruder.post(
        f"/api/v1/locations/{tenant_b.location.id}/kitchen/ticket-items/{item.id}/bump"
    )
    assert r.status_code == 404


def _kds_device_client(tenant, kind="kds"):
    from rest_framework.test import APIClient

    issued = tenancy.issue_device_code(location=tenant.location, kind=kind, actor=tenant.user("gm"))
    registered = tenancy.register_device(code=issued.code, name="Grill screen")
    client = APIClient()
    client.cookies[settings.ORION_DEVICE_COOKIE] = registered.token
    return client


def test_kds_device_works_without_a_signed_in_user(
    tenant_a, tenant_b, menu, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a, expo=False)
    send(tenant_a, menu, django_capture_on_commit_callbacks, {"item_id": menu.fries.id})
    device = _kds_device_client(tenant_a)
    board = device.get(url(tenant_a, f"stations/{st['fry'].id}/board"))
    assert board.status_code == 200
    ticket_id = board.json()["tickets"][0]["id"]
    assert device.post(url(tenant_a, f"tickets/{ticket_id}/bump")).status_code == 200
    # Kitchen only: no checks, no payments, no other location.
    assert device.get(f"/api/v1/locations/{tenant_a.location.id}/checks").status_code == 401
    assert (
        device.get(f"/api/v1/locations/{tenant_b.location.id}/kitchen/stations").status_code == 401
    )
    pos = _kds_device_client(tenant_a, kind="pos")
    assert pos.get(url(tenant_a, "stations")).status_code == 401


def test_kds_device_writes_need_csrf(tenant_a, menu, django_capture_on_commit_callbacks) -> None:
    from rest_framework.test import APIClient

    st = make_stations(tenant_a, expo=False)
    send(tenant_a, menu, django_capture_on_commit_callbacks, {"item_id": menu.fries.id})
    plain = _kds_device_client(tenant_a)
    strict = APIClient(enforce_csrf_checks=True)
    strict.cookies[settings.ORION_DEVICE_COOKIE] = plain.cookies[settings.ORION_DEVICE_COOKIE].value
    ticket = Ticket.objects.get()
    r = strict.post(url(tenant_a, f"tickets/{ticket.id}/bump"))
    assert r.status_code == 403
    assert strict.get(url(tenant_a, f"stations/{st['fry'].id}/board")).status_code == 200
