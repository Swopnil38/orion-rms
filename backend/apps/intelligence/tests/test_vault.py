"""AI-VAULT v1: anomaly flags explain themselves, and the daily reconciliation (PRD §5.10)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from freezegun import freeze_time

from apps.accounts import permissions as perms
from apps.intelligence import selectors
from apps.intelligence.vault import rules as vault
from apps.inventory import services as inventory
from apps.inventory.tests.factories import make_kitchen, stock_up
from apps.menu.tests.factories import make_menu
from apps.orders import selectors as orders_selectors
from apps.orders import services as orders
from apps.orders.models import Check
from apps.orders.tests.factories import approval
from apps.payments import selectors as payment_selectors
from apps.payments import services as payments
from apps.payments.tests.factories import open_drawer

pytestmark = pytest.mark.django_db

DAY = date(2026, 10, 5)
READER = "tmr_fake_1"
ALL = {perms.REPORTS_VIEW, perms.PAYMENTS_CASH_VARIANCE, perms.INVENTORY_VIEW}


def kinds(tenant):  # type: ignore[no-untyped-def]
    return sorted(r.kind for r in selectors.feed(tenant.location, ALL))


def paid_check(tenant, menu, role="server", comp=False):  # type: ignore[no-untyped-def]
    actor = tenant.user(role)
    check = orders.open_check(location=tenant.location, actor=actor)
    check = orders.add_items(
        check=check, items=[{"item_id": menu.fries.id}, {"item_id": menu.soda.id}], actor=actor
    )
    check = orders.send_items(check=check, actor=actor)
    if comp:
        fries = next(i for i in orders_selectors.active_items(check) if i.item_id == menu.fries.id)
        check = orders.apply_discount(
            check=check,
            actor=actor,
            item_id=fries.id,
            comp=True,
            reason="Long wait",
            approval_token=approval(tenant, "orders.comp"),
        )
    check = orders_selectors.get_check(tenant.location, check.id)
    payments.start_card_payment(
        location=tenant.location,
        check_id=check.id,
        amount=int(check.total),
        tip=100,
        actor=actor,
        reader_id=READER,
    )
    return orders.close_check(
        check=orders_selectors.get_check(tenant.location, check.id), actor=actor
    )


@freeze_time("2026-10-05 20:00:00")
def test_vault_flags_a_server_with_an_unusual_comp_rate(tenant_a, monkeypatch) -> None:
    monkeypatch.setattr(vault, "MIN_SERVER_GROSS", 0)
    menu = make_menu(tenant_a)
    for _ in range(3):
        paid_check(tenant_a, menu, "server", comp=True)
        paid_check(tenant_a, menu, "cashier")
    assert vault.server_rate_flags(tenant_a.location, date(2026, 10, 6)) == 1
    rec = selectors.feed(tenant_a.location, ALL).get()
    assert rec.kind == "vault.comp_rate" and rec.domain == "vault"
    assert rec.evidence["server_id"] == tenant_a.user("server").pk
    assert rec.evidence["events"] == 3
    assert rec.evidence["server_rate_bp"] >= 2 * rec.evidence["location_rate_bp"]
    assert "comp" in rec.title and "%" in rec.explanation  # explains the numbers
    # Re-running the rule refreshes, never duplicates.
    assert vault.server_rate_flags(tenant_a.location, date(2026, 10, 6)) == 1
    assert selectors.feed(tenant_a.location, ALL).count() == 1


@freeze_time("2026-10-05 20:00:00")
def test_vault_does_not_flag_rates_below_the_minimums(tenant_a) -> None:
    menu = make_menu(tenant_a)
    for _ in range(3):
        paid_check(tenant_a, menu, "server", comp=True)
        paid_check(tenant_a, menu, "cashier")
    # Under $500 of sales for the server: rates are noise.
    assert vault.server_rate_flags(tenant_a.location, date(2026, 10, 6)) == 0


def test_vault_drawer_variance_and_repeat_shortages(tenant_a) -> None:
    sm = tenant_a.user("shift_manager")
    drawer_id = None
    for day in (3, 4, 5):
        with freeze_time(f"2026-10-0{day} 20:00:00"):
            if drawer_id is None:
                session = open_drawer(tenant_a)
                drawer_id = session.drawer_id
            else:
                session = payments.open_drawer(
                    location=tenant_a.location, drawer_id=drawer_id, opening_float=20_000, actor=sm
                )
            short = 2_500 if day == 5 else 300
            payments.close_drawer(session=session, counted_cash=20_000 - short, actor=sm)
    with freeze_time("2026-10-06 12:00:00"):
        assert vault.drawer_flags(tenant_a.location, date(2026, 10, 6)) == 2
    found = kinds(tenant_a)
    assert found == ["vault.drawer_variance", "vault.repeat_shortages"]
    variance = selectors.feed(tenant_a.location, ALL).get(kind="vault.drawer_variance")
    assert variance.evidence["over_short"] == -2_500 and "$25.00 short" in variance.title
    assert variance.view_permission == perms.PAYMENTS_CASH_VARIANCE
    # A chef with alerts but no cash-variance permission does not see it.
    assert not selectors.feed(tenant_a.location, {perms.INVENTORY_VIEW}).exists()


def test_vault_flags_refunds_after_the_day_closed(tenant_a) -> None:
    menu = make_menu(tenant_a)
    with freeze_time("2026-10-04 20:00:00"):
        check = paid_check(tenant_a, menu)
    with freeze_time("2026-10-05 20:00:00"):
        payment = payment_selectors.payments_for_check(tenant_a.location, check.id).first()
        payments.refund(
            payment=payment,
            amount=300,
            reason="Cold soda",
            actor=tenant_a.user("shift_manager"),
        )
    with freeze_time("2026-10-06 12:00:00"):
        assert vault.late_refund_flags(tenant_a.location, date(2026, 10, 6)) == 1
    rec = selectors.feed(tenant_a.location, ALL).get()
    assert rec.kind == "vault.refund_after_close" and "$3.00" in rec.title
    assert "2026-10-04" in rec.explanation


def test_vault_same_day_refund_is_not_flagged(tenant_a) -> None:
    menu = make_menu(tenant_a)
    with freeze_time("2026-10-05 20:00:00"):
        check = paid_check(tenant_a, menu)
        payment = payment_selectors.payments_for_check(tenant_a.location, check.id).first()
        payments.refund(
            payment=payment, amount=300, reason="Cold", actor=tenant_a.user("shift_manager")
        )
    with freeze_time("2026-10-06 12:00:00"):
        assert vault.late_refund_flags(tenant_a.location, date(2026, 10, 6)) == 0


def test_vault_flags_count_shrinkage_beyond_waste(tenant_a) -> None:
    kitchen = make_kitchen(tenant_a)
    gm = tenant_a.user("gm")
    with freeze_time("2026-10-03 15:00:00"):
        stock_up(tenant_a, kitchen.beef, 10_000, 2)  # 10 kg at 2c/g
        inventory.log_waste(
            location=tenant_a.location,
            reason="spoiled",
            quantity=Decimal(500),
            ingredient_id=kitchen.beef.id,
        )
    with freeze_time("2026-10-05 15:00:00"):
        count = inventory.start_count(location=tenant_a.location, actor=gm)
        inventory.record_counts(
            count=count, lines=[{"ingredient_id": kitchen.beef.id, "counted_quantity": 5_000}]
        )
        inventory.approve_count(count=inventory.submit_count(count=count), actor=gm)
    with freeze_time("2026-10-06 12:00:00"):
        assert vault.shrinkage_flags(tenant_a.location, date(2026, 10, 6)) == 1
    rec = selectors.feed(tenant_a.location, ALL).get()
    assert rec.kind == "vault.shrinkage"
    assert rec.evidence["lost"] == {str(kitchen.beef.id): 9_000}  # 4.5 kg at 2c/g
    assert rec.evidence["wasted"] == {str(kitchen.beef.id): 1_000}
    assert "Ground beef" in rec.explanation


def test_vault_daily_reconciliation_matches_and_flags_a_gap(tenant_a) -> None:
    menu = make_menu(tenant_a)
    with freeze_time("2026-10-05 20:00:00"):
        check = paid_check(tenant_a, menu)
    with freeze_time("2026-10-06 12:00:00"):
        assert vault.reconcile_day(tenant_a.location, DAY) == 0
        # Simulate a payment total that the ledger does not explain.
        Check.objects.filter(pk=check.pk).update(paid_total=int(check.paid_total) + 500)
        assert vault.reconcile_day(tenant_a.location, DAY) == 1
    rec = selectors.feed(tenant_a.location, ALL).get()
    assert rec.kind == "vault.reconciliation" and rec.severity == "critical"
    assert rec.evidence["checks_paid"] - rec.evidence["ledger_paid"] == 500


def test_vault_generate_runs_from_the_daily_task(tenant_a, tenant_b) -> None:
    from apps.intelligence import tasks

    menu = make_menu(tenant_a)
    with freeze_time("2026-10-05 20:00:00"):
        check = paid_check(tenant_a, menu)
        Check.objects.filter(pk=check.pk).update(tip_total=0)
    with freeze_time("2026-10-06 12:00:00"):
        assert tasks.run_daily_rules() == 1
        assert tasks.run_daily_rules() == 0  # guarded per location and day
    assert kinds(tenant_a) == ["vault.reconciliation"]
    assert not selectors.recommendations(tenant_b.location).exists()
