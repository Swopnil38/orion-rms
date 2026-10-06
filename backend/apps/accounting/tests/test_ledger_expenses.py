"""FIN-06 in-house ledger: operating expenses from the finance app post to the books."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from freezegun import freeze_time

from apps.accounting import handlers, tasks
from apps.accounting import ledger_selectors as sel
from apps.accounting import ledger_services as ledger
from apps.accounting.models import EntrySource, JournalEntry
from apps.audit.models import AuditEntry
from apps.finance import selectors as finance_selectors
from apps.finance import services as finance
from apps.finance.events import ExpenseSaved

from .factories import chart

pytestmark = pytest.mark.django_db

NOW = "2026-10-15 15:00:00"


def save(tenant: Any, capture: Any, **data: Any) -> Any:
    payload = {"category": "rent", "amount": 6_200_00, "month": "2026-10", "note": "Lease"}
    payload.update(data)
    with capture(execute=True):
        return finance.save_expense(
            location=tenant.location, data=payload, actor=tenant.user("gm"), expense=None
        )


def net(tenant: Any, code: str) -> int:
    """Net debit balance of one account at the location, all dates."""
    account = chart(tenant)[code]
    return sel.account_balance(tenant.org, account) * (
        1 if account.type in sel.DEBIT_NORMAL else -1
    )


@freeze_time(NOW)
def test_fin06_saving_an_expense_posts_dr_expense_cr_cash(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    expense = save(tenant_a, django_capture_on_commit_callbacks)
    (entry,) = JournalEntry.objects.filter(source=EntrySource.EXPENSE)
    assert entry.source_ref == str(expense.id) and entry.total == 6_200_00
    assert entry.entry_date == date(2026, 10, 1)  # dated at the start of the expense period
    by_code = {ln.account.code: ln for ln in sel.entry_lines(entry)}
    assert int(by_code["6100"].debit) == 6_200_00 and int(by_code["1000"].credit) == 6_200_00
    assert AuditEntry.objects.filter(action="accounting.expense_posted").exists()


@freeze_time(NOW)
@pytest.mark.parametrize(
    ("category", "code"),
    [
        ("rent", "6100"),
        ("utilities", "6200"),
        ("supplies", "6300"),
        ("marketing", "6400"),
        ("repairs", "6500"),
        ("other", "6900"),
    ],
)
def test_fin06_each_expense_category_has_its_own_account(
    tenant_a, django_capture_on_commit_callbacks, category, code
) -> None:
    save(tenant_a, django_capture_on_commit_callbacks, category=category, amount=1_000)
    assert net(tenant_a, code) == 1_000 and net(tenant_a, "1000") == -1_000


@freeze_time(NOW)
def test_fin06_editing_an_expense_reverses_the_old_entry_and_posts_the_new(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    expense = save(tenant_a, django_capture_on_commit_callbacks)
    with django_capture_on_commit_callbacks(execute=True):
        finance.save_expense(
            location=tenant_a.location,
            data={"amount": 7_000_00},
            actor=tenant_a.user("gm"),
            expense=expense,
        )
    assert net(tenant_a, "6100") == 7_000_00  # not 13,200
    entries = JournalEntry.objects.order_by("created_at")
    assert [e.source for e in entries] == [
        EntrySource.EXPENSE,
        EntrySource.REVERSAL,
        EntrySource.EXPENSE,
    ]
    live = sel.live_expense_entry(tenant_a.location, expense.id)
    assert live is not None and live.total == 7_000_00


@freeze_time(NOW)
def test_fin06_voiding_an_expense_posts_a_reversal_that_nets_to_zero(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    expense = save(tenant_a, django_capture_on_commit_callbacks)
    with django_capture_on_commit_callbacks(execute=True):
        finance.void_expense(expense=expense, actor=tenant_a.user("gm"))
    assert net(tenant_a, "6100") == 0 and net(tenant_a, "1000") == 0
    original, reversal = JournalEntry.objects.order_by("created_at")
    assert reversal.source == EntrySource.REVERSAL and reversal.reverses_id == original.id
    assert sel.live_expense_entry(tenant_a.location, expense.id) is None


@freeze_time(NOW)
def test_fin06_voiding_twice_reverses_once(tenant_a, django_capture_on_commit_callbacks) -> None:
    expense = save(tenant_a, django_capture_on_commit_callbacks)
    with django_capture_on_commit_callbacks(execute=True):
        finance.void_expense(expense=expense, actor=tenant_a.user("gm"))
    with django_capture_on_commit_callbacks(execute=True):
        finance.void_expense(expense=expense, actor=tenant_a.user("gm"))  # replay
    assert JournalEntry.objects.count() == 2
    assert ledger.void_expense_entry(location=tenant_a.location, expense_id=expense.id) is None


@freeze_time(NOW)
def test_fin06_a_redelivered_event_does_not_post_twice(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    expense = save(tenant_a, django_capture_on_commit_callbacks)
    event = ExpenseSaved(
        organization_id=tenant_a.org.id,
        location_id=tenant_a.location.id,
        expense_id=expense.id,
        category="rent",
        amount=6_200_00,
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        note="Lease",
        actor_id=None,
        is_edit=False,
    )
    handlers.on_expense_saved(event)
    handlers.on_expense_saved(event)  # same event_id both times
    assert JournalEntry.objects.filter(source=EntrySource.EXPENSE).count() == 2  # 1 + this event
    assert net(tenant_a, "6100") == 6_200_00  # the earlier entry was reversed, only one is live
    handlers.on_expense_saved(event)
    assert JournalEntry.objects.count() == 3


@freeze_time(NOW)
def test_fin06_expense_in_a_locked_period_lands_on_the_first_open_day(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    ledger.lock_period(
        location=tenant_a.location, through=date(2026, 10, 10), actor=tenant_a.user("owner")
    )
    save(tenant_a, django_capture_on_commit_callbacks)
    (entry,) = JournalEntry.objects.filter(source=EntrySource.EXPENSE)
    assert entry.entry_date == date(2026, 10, 11) and "period locked" in entry.memo


@freeze_time(NOW)
def test_fin06_voiding_into_a_locked_period_reverses_on_the_first_open_day(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    expense = save(tenant_a, django_capture_on_commit_callbacks)
    ledger.lock_period(
        location=tenant_a.location, through=date(2026, 10, 10), actor=tenant_a.user("owner")
    )
    with django_capture_on_commit_callbacks(execute=True):
        finance.void_expense(expense=expense, actor=tenant_a.user("gm"))
    reversal = JournalEntry.objects.get(source=EntrySource.REVERSAL)
    assert reversal.entry_date == date(2026, 10, 11)
    assert net(tenant_a, "6100") == 0


@freeze_time(NOW)
def test_fin06_catch_up_task_books_expenses_whose_event_was_missed(tenant_a) -> None:
    expense = finance.save_expense(  # no on-commit callbacks run: the event never arrived
        location=tenant_a.location,
        data={"category": "utilities", "amount": 900, "month": "2026-10", "note": "Power"},
        actor=tenant_a.user("gm"),
    )
    assert JournalEntry.objects.count() == 0
    assert tasks.post_missing_expenses() == 1
    assert tasks.post_missing_expenses() == 0
    assert sel.live_expense_entry(tenant_a.location, expense.id) is not None
    assert net(tenant_a, "6200") == 900


@freeze_time(NOW)
def test_fin06_catch_up_ignores_voided_expenses(tenant_a) -> None:
    expense = finance.save_expense(
        location=tenant_a.location,
        data={"category": "utilities", "amount": 900, "month": "2026-10"},
        actor=tenant_a.user("gm"),
    )
    finance.void_expense(expense=expense, actor=tenant_a.user("gm"))
    assert finance_selectors.expenses(tenant_a.location).count() == 0
    assert tasks.post_missing_expenses() == 0


@freeze_time(NOW)
def test_fin06_expenses_stay_in_their_own_location(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    from apps.tenancy import services as tenancy

    other = tenancy.create_location(brand=tenant_a.location.brand, name="Second", slug="second")
    save(tenant_a, django_capture_on_commit_callbacks)
    here = sel.profit_loss([tenant_a.location], date(2026, 10, 1), date(2026, 10, 31))
    there = sel.profit_loss([other], date(2026, 10, 1), date(2026, 10, 31))
    assert here.total_expenses == 6_200_00 and there.total_expenses == 0
