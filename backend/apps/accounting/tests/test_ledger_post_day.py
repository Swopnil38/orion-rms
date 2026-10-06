"""FIN-06 in-house ledger: posting a closed business day's sales."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from django.db import connection
from freezegun import freeze_time

from apps.accounting import ledger_selectors as sel
from apps.accounting import ledger_services as ledger
from apps.accounting import tasks
from apps.accounting.models import Account, EntrySource, JournalEntry, JournalLine
from apps.audit.models import AuditEntry
from apps.core import errors
from apps.reporting import selectors as reporting

from .factories import DAY, LATER, NOW, sell_day

pytestmark = pytest.mark.django_db
D = date.fromisoformat(DAY)


@freeze_time(NOW)
def _sold(tenant, menu, **kw):  # type: ignore[no-untyped-def]
    return sell_day(tenant, menu, **kw)


def by_key(entry):  # type: ignore[no-untyped-def]
    """The entry's lines keyed by the account's ledger key."""
    return {ln.account.system_key: ln for ln in sel.entry_lines(entry)}


def test_fin06_post_day_books_one_balanced_entry_equal_to_the_eod_report(tenant_a, menu) -> None:
    closed = _sold(tenant_a, menu)
    with freeze_time(LATER):
        entry = ledger.post_day(location=tenant_a.location, day=D, actor=tenant_a.user("gm"))
        eod = reporting.end_of_day(tenant_a.location, D)
    assert entry is not None
    assert entry.source == EntrySource.DAILY_SALES and entry.entry_date == D
    assert entry.reference == f"day:{tenant_a.location.id}:{DAY}"
    stored = list(sel.entry_lines(entry))
    debits = sum(int(x.debit) for x in stored)
    assert debits == sum(int(x.credit) for x in stored) == entry.total > 0
    lines = by_key(entry)
    revenue = sum(
        int(x.credit) for x in sel.entry_lines(entry) if x.account.system_key.startswith("sales:")
    )
    assert revenue == int(eod.totals.net)
    assert int(lines["tax"].credit) == int(eod.totals.tax) == sum(int(c.tax_total) for c in closed)
    assert int(lines["tips"].credit) == int(eod.totals.tips) == 380
    assert int(lines["tender:card"].debit) == int(closed[0].total) + 180
    assert int(lines["tender:cash"].debit) == int(closed[1].total) + 200
    assert lines["tender:cash"].account.code == "1000" and lines["tax"].account.code == "2100"
    assert AuditEntry.objects.filter(action="accounting.day_posted").count() == 1


def test_fin06_sales_by_category_get_their_own_accounts_on_demand(tenant_a, menu) -> None:
    _sold(tenant_a, menu)
    with freeze_time(LATER):
        entry = ledger.post_day(location=tenant_a.location, day=D)
        eod = reporting.end_of_day(tenant_a.location, D)
    assert entry is not None
    sales = {
        a.name: a
        for a in Account.objects.filter(organization=tenant_a.org, system_key__startswith="sales:")
    }
    assert "Sales: Mains" in sales and sales["Sales: Mains"].code.startswith("40")
    revenue = sum(
        int(x.credit) for x in sel.entry_lines(entry) if x.account.system_key.startswith("sales:")
    )
    assert revenue == int(eod.totals.net)


def test_fin06_post_day_is_idempotent(tenant_a, menu) -> None:
    _sold(tenant_a, menu)
    with freeze_time(LATER):
        first = ledger.post_day(location=tenant_a.location, day=D)
        again = ledger.post_day(location=tenant_a.location, day=D)
    assert first is not None and again is not None and again.pk == first.pk
    assert JournalEntry.objects.count() == 1
    assert JournalLine.objects.filter(entry=first).count() == len(list(sel.entry_lines(first)))
    assert AuditEntry.objects.filter(action="accounting.day_posted").count() == 1


def test_fin06_a_posted_day_is_not_rebuilt_when_the_report_later_changes(tenant_a, menu) -> None:
    _sold(tenant_a, menu)
    with freeze_time(LATER):
        first = ledger.post_day(location=tenant_a.location, day=D)
    assert first is not None
    total = first.total
    with freeze_time("2026-10-08 15:00:00"):
        again = ledger.post_day(location=tenant_a.location, day=D)
    assert again is not None and again.total == total


def test_fin06_post_day_refuses_a_day_that_is_not_over(tenant_a, menu) -> None:
    _sold(tenant_a, menu)
    with freeze_time(NOW), pytest.raises(errors.ValidationError):
        ledger.post_day(location=tenant_a.location, day=D)
    assert JournalEntry.objects.count() == 0


def test_fin06_post_day_refuses_a_day_with_open_checks(tenant_a, menu) -> None:
    from apps.payments.tests.factories import ready_check

    with freeze_time(NOW):
        ready_check(tenant_a, menu)  # left open
    with freeze_time(LATER), pytest.raises(errors.BusinessRuleViolation) as exc:
        ledger.post_day(location=tenant_a.location, day=D)
    assert exc.value.code == "open_checks"


def test_fin06_a_day_with_no_sales_posts_nothing(tenant_a) -> None:
    with freeze_time(LATER):
        assert ledger.post_day(location=tenant_a.location, day=D) is None
    assert JournalEntry.objects.count() == 0


def test_fin06_post_day_into_a_locked_period_is_refused(tenant_a, menu) -> None:
    _sold(tenant_a, menu)
    with freeze_time(LATER):
        ledger.lock_period(location=tenant_a.location, through=D, actor=tenant_a.user("owner"))
        with pytest.raises(ledger.PeriodLocked):
            ledger.post_day(location=tenant_a.location, day=D)
    assert JournalEntry.objects.count() == 0


def test_fin06_house_account_charge_debits_receivable(tenant_a, menu) -> None:
    from apps.payments import services as payments

    acct = payments.save_house_account(
        organization=tenant_a.org,
        data={"name": "Acme", "credit_limit": 50_000, "email": "a@x.test"},
        actor=tenant_a.user("gm"),
    )
    closed = _sold(tenant_a, menu, house_account=acct)
    with freeze_time(LATER):
        entry = ledger.post_day(location=tenant_a.location, day=D)
    assert entry is not None
    lines = by_key(entry)
    assert lines["tender:house"].account.code == "1200"
    assert int(lines["tender:house"].debit) == int(closed[2].total)


def test_fin06_the_ledger_follows_a_remapped_account(tenant_a, menu) -> None:
    """Moving the cash ledger key to another account changes where posting lands."""
    owner = tenant_a.user("owner")
    ledger.ensure_chart(organization=tenant_a.org)
    cash = Account.objects.get(organization=tenant_a.org, code="1000")
    Account.objects.filter(pk=cash.pk).update(system_key="")
    till = ledger.create_account(
        organization=tenant_a.org,
        code="1005",
        name="Till",
        type="asset",
        system_key="tender:cash",
        actor=owner,
    )
    _sold(tenant_a, menu)
    with freeze_time(LATER):
        entry = ledger.post_day(location=tenant_a.location, day=D)
    assert entry is not None and by_key(entry)["tender:cash"].account_id == till.id


def test_fin06_task_posts_newly_closed_days_and_is_idempotent(tenant_a, menu) -> None:
    _sold(tenant_a, menu)
    with freeze_time(LATER):  # 2026-10-06: yesterday is the sales day
        assert tasks.post_closed_days() == 1
        assert tasks.post_closed_days() == 0
    assert JournalEntry.objects.filter(source=EntrySource.DAILY_SALES).count() == 1


def test_fin06_task_catches_up_days_missed_while_it_was_down(tenant_a, menu) -> None:
    ledger.ensure_chart(organization=tenant_a.org)
    accounts = {a.code: a for a in sel.accounts(tenant_a.org)}
    ledger.post_entry(  # the last day the worker managed to post
        location=tenant_a.location,
        entry_date=date(2026, 10, 4),
        source=EntrySource.DAILY_SALES,
        reference=f"day:{tenant_a.location.id}:2026-10-04",
        memo="Earlier day",
        lines=[
            ledger.LineSpec(accounts["1000"], 100, 0),
            ledger.LineSpec(accounts["4000"], 0, 100),
        ],
        actor=None,
    )
    _sold(tenant_a, menu)
    with freeze_time("2026-10-08 15:00:00"):  # two quiet days passed
        assert tasks.post_closed_days() == 1
    assert JournalEntry.objects.filter(source=EntrySource.DAILY_SALES, entry_date=D).count() == 1


def test_fin06_task_skips_locked_days_without_failing(tenant_a, menu) -> None:
    _sold(tenant_a, menu)
    with freeze_time(LATER):
        ledger.lock_period(location=tenant_a.location, through=D, actor=tenant_a.user("owner"))
        assert tasks.post_closed_days() == 0
    assert JournalEntry.objects.count() == 0


@pytest.mark.django_db(transaction=True)
def test_fin06_concurrent_post_day_books_the_day_exactly_once(tenant_a, menu) -> None:
    _sold(tenant_a, menu)
    location = tenant_a.location

    def run(_: int) -> int | None:
        try:
            entry = ledger.post_day(location=location, day=D)
            return None if entry is None else int(entry.total)
        finally:
            connection.close()

    with freeze_time(LATER), ThreadPoolExecutor(max_workers=6) as pool:  # freeze outside threads
        results = list(pool.map(run, range(6)))
    assert len(set(results)) == 1 and results[0]
    assert JournalEntry.objects.filter(source=EntrySource.DAILY_SALES).count() == 1
    entry = JournalEntry.objects.get(source=EntrySource.DAILY_SALES)
    lines = list(JournalLine.objects.filter(entry=entry))
    assert sum(int(x.debit) for x in lines) == sum(int(x.credit) for x in lines)
