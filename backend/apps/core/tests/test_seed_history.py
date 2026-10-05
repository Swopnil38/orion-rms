"""`seed_demo --history`: an opt-in, deterministic, idempotent replay of closed trading days.

Every check goes through the real services, so the run is slow; the history test therefore seeds
once and makes all its assertions on that database. The default seed must stay exactly as the
e2e specs expect (empty "today").
"""

from __future__ import annotations

from datetime import date
from zoneinfo import ZoneInfo

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.audit.models import AuditEntry
from apps.core.time import business_day
from apps.engagement.models import Feedback
from apps.floor.models import Reservation, Table
from apps.guests.models import Guest
from apps.inventory.models import StockMovement, WasteEntry
from apps.kitchen.models import Ticket
from apps.menu.models import Item, ItemLocation
from apps.orders.models import ACTIVE_ITEM_STATUSES, Check, OrderItem
from apps.payments.models import Payment, Refund
from apps.staff.models import TimeEntry
from apps.tenancy.models import Location

# on_commit hooks (stock depletion, kitchen tickets, loyalty) only fire outside a test transaction.
pytestmark = pytest.mark.django_db(transaction=True)

DAYS = 2
MARKER = "demo-history"
PAID = ("succeeded", "partially_refunded", "refunded")
TRACKED = (
    Check,
    OrderItem,
    Payment,
    Refund,
    StockMovement,
    WasteEntry,
    TimeEntry,
    Guest,
    Feedback,
    Ticket,
    AuditEntry,
)


def _seed(*, history: bool) -> None:
    call_command("seed_demo", allow_non_debug=True, history=history, days=DAYS, verbosity=0)


def _counts() -> dict[str, int]:
    return {m.__name__: m.objects.count() for m in TRACKED}


def _location() -> Location:
    return Location.objects.get(slug="downtown")


def _local_today() -> date:
    return timezone.now().astimezone(ZoneInfo(_location().timezone)).date()


def test_default_seed_leaves_today_empty() -> None:
    """What the e2e database relies on: no sales, no open checks, nothing 86'd, 7 guests."""
    _seed(history=False)
    assert not Check.objects.filter(external_ref=MARKER).exists()
    assert not Check.objects.filter(status="open").exists()
    assert not Check.objects.filter(business_day__gte=business_day(_location(), timezone.now()))
    assert not Payment.objects.exists()
    assert not Ticket.objects.exists()
    assert not TimeEntry.objects.exists()
    assert not WasteEntry.objects.exists()
    assert not ItemLocation.objects.filter(is_86d=True).exists()
    assert Guest.objects.count() == 7
    assert Reservation.objects.count() == 3


def test_bar_stools_fit_the_floor_plan() -> None:
    """The bar stools are 56 x 56 in a column at x=700, 70 apart, inside an 800-wide plan."""
    _seed(history=False)
    stools = list(Table.objects.filter(zone="bar").order_by("name"))
    assert [t.name for t in stools] == [f"B{i}" for i in range(1, 7)]
    for i, stool in enumerate(stools):
        assert (stool.width, stool.height, stool.x, stool.y) == (56, 56, 700, 60 + i * 70)
    assert max(t.x + t.width for t in Table.objects.all()) <= 800


def test_history_seed() -> None:
    _seed(history=False)
    items = Item.objects.count()
    base = _counts()
    _seed(history=True)
    first = _counts()
    _seed(history=True)  # idempotent: nothing changes the second time
    again = _counts()
    # (the default seed re-grants roles and PINs on every run, which adds audit rows; not history)
    assert {k: v for k, v in again.items() if k != "AuditEntry"} == {
        k: v for k, v in first.items() if k != "AuditEntry"
    }
    assert Item.objects.count() == items

    # It created trading, kitchen, labor, stock and guest data.
    for model in ("Check", "Payment", "StockMovement", "TimeEntry", "Guest", "Ticket"):
        assert first[model] > base[model], model
    history = Check.objects.filter(external_ref=MARKER)
    assert history.exclude(status="closed").count() == 0
    assert history.values("business_day").distinct().count() == DAYS
    assert history.count() >= 40 * DAYS

    # Totals add up: lines to subtotal, subtotal with tax to total, payments to total, tips.
    for check in history:
        lines = OrderItem.objects.filter(check_ref=check, status__in=ACTIVE_ITEM_STATUSES)
        assert int(check.subtotal) == sum(
            (int(i.unit_price) + int(i.modifiers_total)) * i.quantity for i in lines
        )
        assert int(check.total) == (
            int(check.subtotal)
            - int(check.discount_total)
            + int(check.service_charge_total)
            + int(check.tax_total)
        )
        paid = list(Payment.objects.filter(check_ref=check, status__in=PAID))
        assert sum(int(p.amount) for p in paid) == int(check.total)  # settled in full
        # ...and a refund (the only reason they differ) comes off what the check shows as paid.
        assert int(check.paid_total) == sum(int(p.amount) - int(p.refunded_amount) for p in paid)
        assert sum(int(p.tip) - int(p.refunded_tip) for p in paid) == int(check.tip_total)

    # Nothing is dated today (business day or local calendar day), nothing is left open or 86'd.
    location = _location()
    tz = ZoneInfo(location.timezone)
    today, local_today = business_day(location, timezone.now()), _local_today()
    for check in history:
        assert check.business_day < today
        assert check.opened_at.astimezone(tz).date() < local_today
        assert check.closed_at is not None
        assert check.closed_at.astimezone(tz).date() < local_today
    moved = StockMovement.objects.filter(kind__in=("sale", "waste", "sale_reversal"))
    assert moved.exists()
    for movement in moved:
        assert movement.created_at.astimezone(tz).date() < local_today
    for payment in Payment.objects.all():
        assert payment.succeeded_at is not None
        assert payment.succeeded_at.astimezone(tz).date() < local_today
        assert payment.business_day < today
    for entry in TimeEntry.objects.all():
        assert entry.clock_out is not None
        assert entry.clock_out.astimezone(tz).date() < local_today
    for ticket in Ticket.objects.all():
        assert ticket.done_at is not None
        assert ticket.done_at.astimezone(tz).date() < local_today
    assert not Check.objects.filter(status="open").exists()
    assert not ItemLocation.objects.filter(is_86d=True).exists()

    # The mix a dashboard expects: card and cash, tips near 15-22%, adjustments, a refund.
    payments = Payment.objects.filter(status__in=PAID)
    assert set(payments.values_list("tender", flat=True)) == {"card", "cash"}
    tipped = [p for p in payments.filter(tender="card") if int(p.tip) > 0]
    ratio = sum(int(p.tip) / int(p.amount) for p in tipped) / len(tipped)
    assert 0.12 <= ratio <= 0.23
    assert history.filter(discount_total__gt=0).exists()
    assert Refund.objects.exists()
    assert Feedback.objects.filter(status="answered").count() > 6
    assert not StockMovement.objects.filter(kind="sale", quantity__gt=0).exists()
