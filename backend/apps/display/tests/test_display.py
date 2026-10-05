"""POS-11: the customer-facing display (live check, thanks and loyalty prompt, device access)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.conf import settings
from django.utils import timezone
from freezegun import freeze_time
from rest_framework.test import APIClient

from apps.core import errors
from apps.display import selectors, services
from apps.display.models import CustomerDisplay
from apps.engagement import services as engagement
from apps.guests import services as guests
from apps.menu.tests.factories import make_menu
from apps.orders import services as orders
from apps.tenancy import services as tenancy

pytestmark = pytest.mark.django_db


@pytest.fixture
def menu(tenant_a):
    return make_menu(tenant_a)


def open_counter(tenant, menu, *lines, **kwargs):
    cashier = tenant.user("cashier")
    check = orders.open_check(location=tenant.location, actor=cashier, mode="counter", **kwargs)
    if not lines:
        return check
    return orders.add_items(check=check, items=list(lines), actor=cashier)


def pay_and_close(tenant, check):
    orders.apply_payment(check=check, amount=check.total)
    return orders.close_check(check=check, actor=tenant.user("cashier"))


def url(tenant):
    return f"/api/v1/locations/{tenant.location.id}/display"


def device_client(tenant, kind="display"):
    issued = tenancy.issue_device_code(location=tenant.location, kind=kind, actor=tenant.user("gm"))
    registered = tenancy.register_device(code=issued.code, name="Counter screen")
    client = APIClient()
    client.cookies[settings.ORION_DEVICE_COOKIE] = registered.token
    return client


# --- The view ----------------------------------------------------------------------------------


def test_idle_until_a_check_is_presented(tenant_a) -> None:
    view = selectors.current_view(tenant_a.location)
    assert view.state == "idle"
    assert view.lines == []


def test_shows_lines_and_total_of_the_presented_check(tenant_a, menu) -> None:
    check = open_counter(tenant_a, menu, {"item_id": menu.fries.id, "quantity": 2})
    services.present_check(location=tenant_a.location, check_id=check.id)
    view = selectors.current_view(tenant_a.location)
    assert view.state == "order"
    assert view.number == check.number
    assert [(line.name, line.quantity) for line in view.lines] == [("Fries", 2)]
    assert view.total == check.total
    assert view.total > 0
    assert view.balance_due == check.total


def test_follows_the_check_as_lines_change(tenant_a, menu) -> None:
    check = open_counter(tenant_a, menu, {"item_id": menu.fries.id})
    services.present_check(location=tenant_a.location, check_id=check.id)
    first = selectors.current_view(tenant_a.location)
    orders.add_items(check=check, items=[{"item_id": menu.soda.id}], actor=tenant_a.user("cashier"))
    second = selectors.current_view(tenant_a.location)
    assert len(second.lines) == len(first.lines) + 1
    assert second.total > first.total


def test_an_empty_check_shows_idle(tenant_a, menu) -> None:
    check = open_counter(tenant_a, menu)
    services.present_check(location=tenant_a.location, check_id=check.id)
    assert selectors.current_view(tenant_a.location).state == "idle"


def test_clearing_an_open_check_goes_idle_and_is_repeatable(tenant_a, menu) -> None:
    check = open_counter(tenant_a, menu, {"item_id": menu.fries.id})
    services.present_check(location=tenant_a.location, check_id=check.id)
    services.present_check(location=tenant_a.location, check_id=None)
    services.present_check(location=tenant_a.location, check_id=None)
    assert selectors.current_view(tenant_a.location).state == "idle"
    assert CustomerDisplay.objects.count() == 1  # one row per location, however often it is set


def test_voided_check_goes_idle(tenant_a, menu) -> None:
    check = open_counter(tenant_a, menu, {"item_id": menu.fries.id})
    services.present_check(location=tenant_a.location, check_id=check.id)
    CustomerDisplay.objects.update()
    type(check).objects.filter(pk=check.pk).update(status="voided")
    assert selectors.current_view(tenant_a.location).state == "idle"


def test_payment_shows_thanks_then_returns_to_idle(tenant_a, menu) -> None:
    with freeze_time("2026-10-05 12:00:00") as clock:
        check = open_counter(tenant_a, menu, {"item_id": menu.fries.id})
        services.present_check(location=tenant_a.location, check_id=check.id)
        pay_and_close(tenant_a, check)
        view = selectors.current_view(tenant_a.location)
        assert view.state == "thanks"
        assert view.paid_total == view.total
        assert view.thanks_until is not None
        # The POS clears the display after payment; the thank-you must survive that.
        services.present_check(location=tenant_a.location, check_id=None)
        assert selectors.current_view(tenant_a.location).state == "thanks"
        clock.tick(timedelta(seconds=selectors.THANKS_FOR.total_seconds() + 1))
        assert selectors.current_view(tenant_a.location).state == "idle"


def test_thanks_invites_an_unknown_guest_to_join_loyalty(tenant_a, menu) -> None:
    check = open_counter(tenant_a, menu, {"item_id": menu.fries.id})
    services.present_check(location=tenant_a.location, check_id=check.id)
    pay_and_close(tenant_a, check)
    view = selectors.current_view(tenant_a.location)
    assert view.loyalty is None
    assert view.loyalty_invite is True


def test_thanks_shows_points_for_a_loyalty_guest(tenant_a, menu) -> None:
    guest = guests.create_guest(
        organization=tenant_a.org, data={"first_name": "Ada", "last_name": "Lovelace"}
    )
    check = open_counter(tenant_a, menu, {"item_id": menu.fries.id}, guest_id=guest.id)
    services.present_check(location=tenant_a.location, check_id=check.id)
    check = pay_and_close(tenant_a, check)
    engagement.sync_check_earn(organization_id=tenant_a.org.id, check_id=check.id)
    view = selectors.current_view(tenant_a.location)
    assert view.state == "thanks"
    assert view.loyalty is not None
    assert view.loyalty.first_name == "Ada"
    assert view.loyalty.points_earned > 0
    assert view.loyalty.balance >= view.loyalty.points_earned
    assert view.loyalty_invite is False


def test_view_leaks_nothing_staff_only(tenant_a, menu, client_for) -> None:
    check = open_counter(
        tenant_a,
        menu,
        {"item_id": menu.fries.id, "notes": "no salt", "allergy": "Peanuts"},
        notes="VIP",
    )
    services.present_check(location=tenant_a.location, check_id=check.id)
    body = client_for(tenant_a.user("gm")).get(url(tenant_a)).json()
    text = str(body).lower()
    for secret in ("peanuts", "no salt", "vip", "cashier alpha", "server alpha"):
        assert secret not in text


def test_cannot_present_a_check_from_another_location(tenant_a, tenant_b, menu) -> None:
    menu_b = make_menu(tenant_b)
    other = open_counter(tenant_b, menu_b, {"item_id": menu_b.fries.id})
    with pytest.raises(errors.NotFound):
        services.present_check(location=tenant_a.location, check_id=other.id)
    assert not CustomerDisplay.objects.exists()


# --- API: permissions and tenant isolation -----------------------------------------------------


def test_cashier_presents_and_the_display_device_reads(tenant_a, menu, client_for) -> None:
    check = open_counter(tenant_a, menu, {"item_id": menu.fries.id})
    cashier = client_for(tenant_a.user("cashier"))
    shown = cashier.put(url(tenant_a), {"check_id": str(check.id)}, format="json")
    assert shown.status_code == 200
    assert shown.json()["state"] == "order"

    body = device_client(tenant_a).get(url(tenant_a)).json()
    assert body["state"] == "order"
    assert body["number"] == check.number
    assert body["lines"][0]["name"] == "Fries"
    assert body["total"] == {"amount": int(check.total), "currency": tenant_a.location.currency}


def test_permissions_who_can_present_and_who_can_see(tenant_a, menu, client_for) -> None:
    check = open_counter(tenant_a, menu, {"item_id": menu.fries.id})
    payload = {"check_id": str(check.id)}
    for role in ("cook", "host", "staff"):
        client = client_for(tenant_a.user(role))
        assert client.put(url(tenant_a), payload, format="json").status_code == 403, role
        assert client.get(url(tenant_a)).status_code == 403, role
    server = client_for(tenant_a.user("server"))
    assert server.put(url(tenant_a), payload, format="json").status_code == 200
    assert client_for(tenant_a.user("shift_manager")).get(url(tenant_a)).status_code == 200


def test_display_device_is_read_only_and_sees_nothing_else(tenant_a, tenant_b, menu) -> None:
    check = open_counter(tenant_a, menu, {"item_id": menu.fries.id})
    device = device_client(tenant_a)
    loc = f"/api/v1/locations/{tenant_a.location.id}"
    assert device.put(url(tenant_a), {"check_id": str(check.id)}, format="json").status_code == 401
    assert device.get(f"{loc}/checks").status_code == 401
    assert device.get(f"{loc}/checks/{check.id}").status_code == 401
    assert device.get(f"{loc}/kitchen/stations").status_code == 401
    assert device.get(f"{loc}/menu/items").status_code == 401
    # Not another location either.
    assert device.get(url(tenant_b)).status_code == 401


def test_other_device_kinds_cannot_read_the_display(tenant_a) -> None:
    for kind in ("kds", "pos", "host"):
        assert device_client(tenant_a, kind=kind).get(url(tenant_a)).status_code == 401, kind


def test_display_device_cannot_use_kitchen_or_kds_devices_the_display(tenant_a) -> None:
    device = device_client(tenant_a)
    assert (
        device.get(f"/api/v1/locations/{tenant_a.location.id}/kitchen/counter-orders").status_code
        == 401
    )


def test_other_org_gets_404(tenant_a, tenant_b, menu, client_for) -> None:
    check = open_counter(tenant_a, menu, {"item_id": menu.fries.id})
    owner_b = client_for(tenant_b.user("owner"))
    assert owner_b.get(url(tenant_a)).status_code == 404
    r = owner_b.put(url(tenant_a), {"check_id": str(check.id)}, format="json")
    assert r.status_code == 404
    assert not CustomerDisplay.objects.exists()


def test_present_rejects_a_missing_check_id(tenant_a, client_for) -> None:
    r = client_for(tenant_a.user("cashier")).put(url(tenant_a), {}, format="json")
    assert r.status_code == 400


def test_the_display_row_is_per_location_and_replayed_present_is_harmless(tenant_a, menu) -> None:
    check = open_counter(tenant_a, menu, {"item_id": menu.fries.id})
    for _ in range(3):
        services.present_check(location=tenant_a.location, check_id=check.id)
    assert CustomerDisplay.objects.filter(location=tenant_a.location).count() == 1
    assert timezone.now() >= CustomerDisplay.objects.get().presented_at


def test_realtime_event_fires_when_the_presented_check_changes(
    tenant_a, menu, monkeypatch, django_capture_on_commit_callbacks
) -> None:
    sent: list[tuple[str, str]] = []
    from apps.core import realtime

    monkeypatch.setattr(
        realtime, "broadcast", lambda loc, topic, event, data=None: sent.append((topic, event))
    )
    other = open_counter(tenant_a, menu, {"item_id": menu.soda.id})
    shown = open_counter(tenant_a, menu, {"item_id": menu.fries.id})
    with django_capture_on_commit_callbacks(execute=True):
        services.present_check(location=tenant_a.location, check_id=shown.id)
    sent.clear()
    with django_capture_on_commit_callbacks(execute=True):
        orders.add_items(
            check=shown, items=[{"item_id": menu.soda.id}], actor=tenant_a.user("cashier")
        )
    assert ("display", "display.updated") in sent
    sent.clear()
    with django_capture_on_commit_callbacks(execute=True):
        orders.add_items(
            check=other, items=[{"item_id": menu.soda.id}], actor=tenant_a.user("cashier")
        )
    assert ("display", "display.updated") not in sent
