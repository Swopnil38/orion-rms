"""POS-01..03, POS-05, POS-06 and J-03 acceptance criteria at the service layer."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from freezegun import freeze_time

from apps.accounts import permissions as perms
from apps.audit.models import AuditEntry
from apps.core import errors
from apps.floor import services as floor
from apps.floor.models import Seating
from apps.floor.tests.factories import make_floor
from apps.guests import services as guests
from apps.inventory import selectors as inventory_selectors
from apps.inventory.tests.factories import make_kitchen, stock_up
from apps.menu import services as menu_services
from apps.menu.tests.factories import make_menu, option
from apps.orders import services
from apps.orders.models import CheckStatus, ItemStatus, OrderItem
from apps.orders.tests.factories import approval, burger_line, open_with

pytestmark = pytest.mark.django_db


@pytest.fixture
def menu(tenant_a):
    return make_menu(tenant_a)


# --- POS-01 order entry ---------------------------------------------------------------------------


def test_pos01_server_prices_items_ignoring_client(tenant_a, menu) -> None:
    bacon = option(menu.extras, "Bacon")
    check = open_with(
        tenant_a,
        menu,
        burger_line(
            menu,
            quantity=2,
            seat=1,
            unit_price=1,  # ignored: clients never price
            modifiers=[
                {"option_id": str(option(menu.temp, "Rare").id)},
                {"option_id": str(bacon.id)},
            ],
        ),
    )
    item = check.items.get()
    assert item.unit_price == 1650 and item.modifiers_total == 250
    assert item.line_subtotal == (1650 + 250) * 2
    assert check.subtotal == 3800
    assert check.tax_total == 333  # 8.75% of 3800 = 332.5 → half-up
    assert check.total == 4133
    assert item.station == "grill" and item.course == "main"


def test_pos01_required_modifier_is_enforced(tenant_a, menu) -> None:
    with pytest.raises(errors.ValidationError) as exc:
        open_with(tenant_a, menu, {"item_id": menu.burger.id})
    assert exc.value.code == "modifiers_invalid"


def test_pos01_86d_item_cannot_be_added_or_sent(tenant_a, menu) -> None:
    check = open_with(tenant_a, menu, {"item_id": menu.fries.id})
    menu_services.set_86(item=menu.fries, location=tenant_a.location, is_86d=True)
    with pytest.raises(errors.Conflict) as exc:
        services.add_items(
            check=check, items=[{"item_id": menu.fries.id}], actor=tenant_a.user("server")
        )
    assert exc.value.code == "item_86d"
    with pytest.raises(errors.Conflict) as exc:
        services.send_items(check=check, actor=tenant_a.user("server"))
    assert exc.value.code == "item_86d"


def test_pos09_replayed_client_ids_create_nothing_twice(tenant_a, menu) -> None:
    from apps.core.ids import uuid7

    check_id, item_id = uuid7(), uuid7()
    first = open_with(tenant_a, menu, client_id=check_id)
    again = open_with(tenant_a, menu, client_id=check_id)
    assert first.id == again.id == check_id
    for _ in range(2):
        services.add_items(
            check=first,
            items=[{"id": item_id, "item_id": menu.soda.id}],
            actor=tenant_a.user("server"),
        )
    assert first.items.count() == 1


def test_check_numbers_count_up_per_business_day(tenant_a, menu) -> None:
    a = open_with(tenant_a, menu)
    b = open_with(tenant_a, menu)
    assert (a.number, b.number) == (1, 2)


def test_unsent_items_can_change_sent_items_cannot(tenant_a, menu) -> None:
    check = open_with(tenant_a, menu, {"item_id": menu.soda.id})
    item = check.items.get()
    check = services.update_item(item=item, data={"quantity": 3})
    assert check.subtotal == 900
    services.send_items(check=check, actor=tenant_a.user("server"))
    with pytest.raises(errors.InvalidTransition):
        services.update_item(item=item, data={"quantity": 1})


# --- POS-02 tables and checks ---------------------------------------------------------------------


def _seat(tenant, tables, covers=2, **kwargs):
    return floor.seat(
        location=tenant.location, table_ids=[t.id for t in tables], covers=covers, **kwargs
    )


def test_pos02_check_for_seating_carries_table_guest_and_allergies(tenant_a, menu) -> None:
    _, tables = make_floor(tenant_a)
    guest = guests.create_guest(
        organization=tenant_a.org, data={"first_name": "Ada", "allergies": ["peanut"]}
    )
    seating = _seat(tenant_a, [tables["1"], tables["2"]], covers=4, guest_id=guest.id)
    check = open_with(tenant_a, menu, seating_id=seating.id)
    assert check.table_label == "1, 2"
    assert check.covers == 4 and check.guest_id == guest.id
    assert "peanut" in check.notes


def test_pos02_transfer_items_and_merge_checks(tenant_a, menu) -> None:
    a = open_with(tenant_a, menu, {"item_id": menu.soda.id}, {"item_id": menu.fries.id})
    b = open_with(tenant_a, menu, {"item_id": menu.soda.id})
    fries = a.items.get(name="Fries")
    services.transfer_items(source=a, target=b, item_ids=[fries.id])
    a.refresh_from_db()
    b.refresh_from_db()
    assert (a.subtotal, b.subtotal) == (300, 895)
    merged = services.merge_checks(into=a, other=b)
    b.refresh_from_db()
    assert merged.subtotal == 1195 and b.status == CheckStatus.VOIDED
    assert b.items.count() == 0


def test_pos02_transfer_check_to_another_server_is_audited(tenant_a, menu) -> None:
    check = open_with(tenant_a, menu)
    other = tenant_a.user("cashier")
    services.transfer_check(check=check, server_id=other.pk, actor=tenant_a.user("gm"))
    check.refresh_from_db()
    assert check.server_id == other.pk
    assert AuditEntry.objects.filter(action="orders.check_transferred").exists()


def test_transfer_to_someone_outside_location_is_not_found(tenant_a, tenant_b, menu) -> None:
    check = open_with(tenant_a, menu)
    with pytest.raises(errors.NotFound):
        services.transfer_check(
            check=check, server_id=tenant_b.user("server").pk, actor=tenant_a.user("gm")
        )


# --- POS-03 courses -------------------------------------------------------------------------------


def test_pos03_send_hold_and_fire_course(tenant_a, menu) -> None:
    check = open_with(tenant_a, menu, {"item_id": menu.fries.id}, burger_line(menu, course="main"))
    check = services.hold_course(check=check, course="main")
    check = services.send_items(check=check, actor=tenant_a.user("server"))
    statuses = dict(check.items.values_list("name", "status"))
    assert statuses == {"Fries": ItemStatus.SENT, "Burger": ItemStatus.HELD}
    services.fire_course(check=check, course="main")
    assert check.items.get(name="Burger").status == ItemStatus.SENT


def test_pos03_fire_at_time_fires_when_due(tenant_a, menu) -> None:
    check = open_with(tenant_a, menu, burger_line(menu))
    at = timezone.now() + timedelta(minutes=20)
    services.hold_course(check=check, course="main", fire_at=at)
    assert services.fire_due_items(now=at - timedelta(minutes=1)) == 0
    assert services.fire_due_items(now=at) == 1
    assert check.items.get().status == ItemStatus.SENT
    assert services.fire_due_items(now=at) == 0  # nothing twice


def test_send_is_idempotent(tenant_a, menu) -> None:
    check = open_with(tenant_a, menu, {"item_id": menu.soda.id})
    services.send_items(check=check, actor=tenant_a.user("server"))
    sent_at = check.items.get().sent_at
    services.send_items(check=check, actor=tenant_a.user("server"))
    assert check.items.get().sent_at == sent_at


def test_sending_depletes_inventory_and_seating_shows_ordered(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    kitchen = make_kitchen(tenant_a)
    stock_up(tenant_a, kitchen.potato, 10_000, 1)
    _, tables = make_floor(tenant_a)
    seating = _seat(tenant_a, [tables["3"]])
    with django_capture_on_commit_callbacks(execute=True):
        check = open_with(
            tenant_a, kitchen.menu, {"item_id": kitchen.menu.fries.id}, seating_id=seating.id
        )
        services.send_items(check=check, actor=tenant_a.user("server"))
    on_hand = inventory_selectors.on_hand_from_ledger(tenant_a.location, kitchen.potato)
    assert on_hand == Decimal(10_000) - Decimal(250)  # 200 g at 80 % yield
    assert Seating.objects.get(pk=seating.id).status == "ordered"


# --- POS-05 voids, discounts, comps (J-03) --------------------------------------------------------


def test_j03_void_sent_item_needs_reason_and_manager_pin(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    server = tenant_a.user("server")
    check = open_with(tenant_a, menu, burger_line(menu))
    services.send_items(check=check, actor=server)
    item = check.items.get()
    with pytest.raises(errors.ValidationError):
        services.void_item(item=item, actor=server, reason="")
    with pytest.raises(errors.PermissionDenied) as exc:
        services.void_item(item=item, actor=server, reason="Guest changed mind")
    assert exc.value.code == "approval_required"
    token = approval(tenant_a, perms.ORDERS_VOID_SENT_ITEM)
    check = services.void_item(
        item=item, actor=server, reason="Guest changed mind", approval_token=token
    )
    assert check.total == 0
    entry = AuditEntry.objects.get(action="orders.item_voided")
    assert entry.actor_id == server.pk and entry.reason == "Guest changed mind"
    assert (
        entry.before["line_total"] > 0
        and entry.after["approved_by"] == tenant_a.user("shift_manager").pk
    )
    # The token was single-use.
    other = open_with(tenant_a, menu, burger_line(menu))
    services.send_items(check=other, actor=server)
    with pytest.raises(errors.PermissionDenied) as exc:
        services.void_item(item=other.items.get(), actor=server, reason="x", approval_token=token)
    assert exc.value.code == "approval_invalid"


def test_void_unsent_item_needs_no_approval(tenant_a, menu) -> None:
    check = open_with(tenant_a, menu, {"item_id": menu.soda.id})
    check = services.void_item(item=check.items.get(), actor=tenant_a.user("server"))
    assert check.total == 0 and check.items.get().status == ItemStatus.REMOVED


def test_void_not_made_puts_stock_back(tenant_a, django_capture_on_commit_callbacks) -> None:
    kitchen = make_kitchen(tenant_a)
    stock_up(tenant_a, kitchen.potato, 1000, 1)
    gm = tenant_a.user("gm")
    with django_capture_on_commit_callbacks(execute=True):
        check = open_with(tenant_a, kitchen.menu, {"item_id": kitchen.menu.fries.id})
        services.send_items(check=check, actor=gm)
    with django_capture_on_commit_callbacks(execute=True):
        services.void_item(item=check.items.get(), actor=gm, reason="Wrong table", was_made=False)
    assert inventory_selectors.on_hand_from_ledger(tenant_a.location, kitchen.potato) == 1000


def test_pos05_discount_within_limit_needs_no_approval(tenant_a, menu) -> None:
    services.update_settings(
        location=tenant_a.location, data={"discount_limit_without_approval_bp": 1000}
    )
    discount = services.save_discount(
        organization=tenant_a.org, data={"name": "Staff 10", "kind": "percent", "value": 1000}
    )
    check = open_with(tenant_a, menu, {"item_id": menu.fries.id})
    check = services.apply_discount(
        check=check, actor=tenant_a.user("server"), discount_id=discount.id
    )
    assert check.discount_total == 60  # 59.5 → 60
    assert AuditEntry.objects.filter(action="orders.discount_applied").exists()


def test_pos05_discount_over_limit_needs_approval(tenant_a, menu) -> None:
    check = open_with(tenant_a, menu, {"item_id": menu.fries.id})
    server = tenant_a.user("server")
    with pytest.raises(errors.PermissionDenied):
        services.apply_discount(
            check=check, actor=server, kind="amount", value=100, reason="Late food"
        )
    token = approval(tenant_a, perms.ORDERS_DISCOUNT)
    check = services.apply_discount(
        check=check,
        actor=server,
        kind="amount",
        value=100,
        reason="Late food",
        approval_token=token,
    )
    assert check.discount_total == 100
    applied = check.discounts.get()
    assert applied.approved_by_id == tenant_a.user("shift_manager").pk


def test_pos05_comp_item_and_remove(tenant_a, menu) -> None:
    gm = tenant_a.user("gm")
    check = open_with(tenant_a, menu, {"item_id": menu.fries.id}, {"item_id": menu.soda.id})
    soda = check.items.get(name="Soda")
    check = services.apply_discount(
        check=check, actor=gm, comp=True, item_id=soda.id, reason="Birthday"
    )
    assert check.subtotal - check.discount_total == 595
    assert OrderItem.objects.get(pk=soda.id).is_comp
    check = services.remove_discount(check=check, applied_id=check.discounts.get().id, actor=gm)
    assert check.discount_total == 0


def test_comp_requires_reason(tenant_a, menu) -> None:
    check = open_with(tenant_a, menu, {"item_id": menu.fries.id})
    with pytest.raises(errors.ValidationError):
        services.apply_discount(check=check, actor=tenant_a.user("gm"), comp=True)


# --- POS-06 taxes and service charges -------------------------------------------------------------


def test_pos06_auto_gratuity_for_large_parties(tenant_a, menu) -> None:
    services.update_settings(
        location=tenant_a.location, data={"auto_gratuity_party_size": 6, "auto_gratuity_bp": 1800}
    )
    small = open_with(tenant_a, menu, {"item_id": menu.fries.id}, covers=5)
    large = open_with(tenant_a, menu, {"item_id": menu.fries.id}, covers=6)
    assert small.service_charge_total == 0
    assert large.service_charge_total == 107  # 18% of 595 = 107.1
    assert large.total == 595 + 107 + 52  # tax 52.06 on food only


def test_pos06_tax_inclusive_location(tenant_a, menu) -> None:
    tenant_a.location.prices_include_tax = True
    tenant_a.location.save()
    check = open_with(tenant_a, menu, {"item_id": menu.fries.id})
    assert check.total == 595 and check.tax_total == 48  # 595 - 595/1.0875 = 47.9


# --- Closing, reopening (POS-04 AC at the check level) --------------------------------------------


def test_pos04_cannot_close_until_payments_equal_total(tenant_a, menu) -> None:
    server = tenant_a.user("server")
    check = open_with(tenant_a, menu, {"item_id": menu.soda.id})
    services.send_items(check=check, actor=server)
    with pytest.raises(errors.BusinessRuleViolation) as exc:
        services.close_check(check=check, actor=server)
    assert exc.value.code == "balance_due"
    services.apply_payment(check=check, amount=100)
    with pytest.raises(errors.BusinessRuleViolation):
        services.close_check(check=check, actor=server)
    with pytest.raises(errors.BusinessRuleViolation) as exc:
        services.apply_payment(check=check, amount=10_000)
    assert exc.value.code == "overpayment"
    check.refresh_from_db()
    services.apply_payment(check=check, amount=check.balance_due, tip=50)
    check = services.close_check(check=check, actor=server)
    assert check.status == CheckStatus.CLOSED and check.tip_total == 50
    assert services.close_check(check=check, actor=server).status == CheckStatus.CLOSED


def test_closing_last_check_closes_seating_and_records_visit(tenant_a, menu) -> None:
    _, tables = make_floor(tenant_a)
    guest = guests.create_guest(organization=tenant_a.org, data={"first_name": "Bo"})
    seating = _seat(tenant_a, [tables["4"]], guest_id=guest.id)
    check = open_with(tenant_a, menu, {"item_id": menu.soda.id}, seating_id=seating.id)
    services.send_items(check=check, actor=tenant_a.user("server"))
    services.print_check(check=check)
    assert Seating.objects.get(pk=seating.id).status == "check_dropped"
    check.refresh_from_db()
    services.apply_payment(check=check, amount=check.total)
    assert Seating.objects.get(pk=seating.id).status == "paid"
    services.close_check(check=check, actor=tenant_a.user("server"))
    assert Seating.objects.get(pk=seating.id).status == "closed"
    guest.refresh_from_db()
    assert guest.visit_count == 1


def test_j02_counter_check_sends_on_close(tenant_a, menu) -> None:
    cashier = tenant_a.user("cashier")
    check = open_with(tenant_a, menu, {"item_id": menu.fries.id}, mode="counter")
    services.apply_payment(check=check, amount=check.total)
    check = services.close_check(check=check, actor=cashier)
    assert check.items.get().status == ItemStatus.SENT
    assert check.number == 1


def test_table_check_with_unsent_items_cannot_close(tenant_a, menu) -> None:
    check = open_with(tenant_a, menu, {"item_id": menu.soda.id})
    services.apply_payment(check=check, amount=check.total)
    with pytest.raises(errors.BusinessRuleViolation) as exc:
        services.close_check(check=check, actor=tenant_a.user("server"))
    assert exc.value.code == "unsent_items"


def test_reopen_needs_approval_and_is_audited(tenant_a, menu) -> None:
    server = tenant_a.user("server")
    check = open_with(tenant_a, menu, {"item_id": menu.soda.id})
    services.send_items(check=check, actor=server)
    services.apply_payment(check=check, amount=check.total)
    check = services.close_check(check=check, actor=server)
    with pytest.raises(errors.PermissionDenied):
        services.reopen_check(check=check, actor=server, reason="Add dessert")
    token = approval(tenant_a, perms.ORDERS_REOPEN)
    check = services.reopen_check(
        check=check, actor=server, reason="Add dessert", approval_token=token
    )
    assert check.status == CheckStatus.OPEN
    assert AuditEntry.objects.filter(action="orders.check_reopened").exists()


def test_void_check_with_payments_is_refused(tenant_a, menu) -> None:
    check = open_with(tenant_a, menu, {"item_id": menu.soda.id})
    services.apply_payment(check=check, amount=100)
    with pytest.raises(errors.InvalidTransition):
        services.void_check(check=check, actor=tenant_a.user("gm"), reason="x")


def test_refund_cannot_exceed_paid(tenant_a, menu) -> None:
    check = open_with(tenant_a, menu, {"item_id": menu.soda.id})
    services.apply_payment(check=check, amount=100)
    with pytest.raises(errors.BusinessRuleViolation):
        services.apply_payment(check=check, amount=-200)


@freeze_time("2026-10-04 23:30:00")
def test_business_day_assigned_from_location_cutoff(tenant_a, menu) -> None:
    check = open_with(tenant_a, menu)
    assert check.business_day.isoformat() in {"2026-10-04", "2026-10-03"}
