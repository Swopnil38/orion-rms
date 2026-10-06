"""FIN-06 in-house ledger: manual entries, reversal, append-only rows, period locks."""

from __future__ import annotations

from datetime import date

import pytest
from django.db import IntegrityError, ProgrammingError, connection, transaction
from freezegun import freeze_time

from apps.accounting import ledger_selectors as sel
from apps.accounting import ledger_services as ledger
from apps.accounting.models import EntrySource, JournalEntry, JournalLine, PeriodLock
from apps.audit.models import AuditEntry
from apps.core import errors

from .factories import DAY, LATER, chart, manual

pytestmark = pytest.mark.django_db

D = date.fromisoformat(DAY)


def lines(tenant, *specs):  # type: ignore[no-untyped-def]
    accounts = chart(tenant)
    return [{"account_id": str(accounts[code].id), "debit": d, "credit": c} for code, d, c in specs]


def post(tenant, specs, **kw):  # type: ignore[no-untyped-def]
    return ledger.post_manual_entry(
        location=tenant.location,
        entry_date=kw.pop("day", D),
        lines=lines(tenant, *specs),
        memo=kw.pop("memo", "Adjustment"),
        actor=tenant.user("owner"),
        **kw,
    )


@freeze_time(LATER)
def test_fin06_manual_entry_balances_and_is_audited(tenant_a) -> None:
    entry = post(tenant_a, [("6100", 120_00, 0), ("1000", 0, 120_00)])
    assert entry.source == EntrySource.MANUAL and entry.total == 120_00
    stored = list(sel.entry_lines(entry))
    assert sum(int(x.debit) for x in stored) == sum(int(x.credit) for x in stored) == 120_00
    assert AuditEntry.objects.filter(
        action="accounting.entry_posted", object_id=str(entry.id), location_id=tenant_a.location.id
    ).exists()


@freeze_time(LATER)
@pytest.mark.parametrize(
    "specs",
    [
        [("6100", 100, 0), ("1000", 0, 99)],  # off by one cent
        [("6100", 100, 0)],  # a single line
        [("6100", 0, 0), ("1000", 0, 0)],  # zero amounts
        [("6100", 100, 100), ("1000", 0, 0)],  # both sides on one line
        [("6100", -100, 0), ("1000", 0, -100)],  # negatives that would "balance"
        [("6100", 100, 0), ("1000", 0, 100), ("2100", 0, 0)],  # a dead zero line
    ],
)
def test_fin06_invalid_entries_are_rejected_and_nothing_is_written(tenant_a, specs) -> None:
    with pytest.raises(errors.ValidationError):
        post(tenant_a, specs)
    assert JournalEntry.objects.count() == 0 and JournalLine.objects.count() == 0


@freeze_time(LATER)
def test_fin06_unbalanced_entry_error_names_the_totals(tenant_a) -> None:
    with pytest.raises(ledger.UnbalancedEntry) as exc:
        post(tenant_a, [("6100", 100, 0), ("1000", 0, 99)])
    assert exc.value.code == "unbalanced_entry" and "100" in exc.value.message


@freeze_time(LATER)
def test_fin06_amounts_must_be_integers_never_floats(tenant_a) -> None:
    accounts = chart(tenant_a)
    for bad in (10.5, "10", True, None):
        with pytest.raises(errors.ValidationError):
            ledger.post_manual_entry(
                location=tenant_a.location,
                entry_date=D,
                lines=[
                    {"account_id": str(accounts["6100"].id), "debit": bad},
                    {"account_id": str(accounts["1000"].id), "credit": bad},
                ],
                memo="x",
                actor=tenant_a.user("owner"),
            )


@freeze_time(LATER)
def test_fin06_manual_entry_needs_a_memo_and_a_known_account_and_not_the_future(
    tenant_a, tenant_b
) -> None:
    with pytest.raises(errors.ValidationError):
        post(tenant_a, [("6100", 5, 0), ("1000", 0, 5)], memo="  ")
    foreign = chart(tenant_b)["1000"]
    own = chart(tenant_a)["6100"]
    with pytest.raises(errors.ValidationError):  # another organization's account
        ledger.post_manual_entry(
            location=tenant_a.location,
            entry_date=D,
            lines=[
                {"account_id": str(own.id), "debit": 5},
                {"account_id": str(foreign.id), "credit": 5},
            ],
            memo="x",
            actor=tenant_a.user("owner"),
        )
    with pytest.raises(errors.ValidationError):
        post(tenant_a, [("6100", 5, 0), ("1000", 0, 5)], day=date(2026, 10, 9))


@freeze_time(LATER)
def test_fin06_same_reference_returns_the_first_entry_and_posts_once(tenant_a) -> None:
    first = manual(tenant_a, "6100", "1000", 700, reference="ref-1")
    again = manual(tenant_a, "6100", "1000", 700, reference="ref-1")
    assert again.pk == first.pk
    assert JournalEntry.objects.count() == 1 and JournalLine.objects.count() == 2
    assert AuditEntry.objects.filter(action="accounting.entry_posted").count() == 1


@freeze_time(LATER)
def test_fin06_reference_is_unique_per_location_not_per_organization(tenant_a) -> None:
    from apps.tenancy import services as tenancy

    other = tenancy.create_location(brand=tenant_a.location.brand, name="Second", slug="second")
    a = manual(tenant_a, "6100", "1000", 100, reference="same")
    b = manual(tenant_a, "6100", "1000", 100, reference="same", location=other)
    assert a.pk != b.pk and a.location_id != b.location_id


@freeze_time(LATER)
def test_fin06_reversal_nets_the_original_to_zero_and_leaves_it_in_place(tenant_a) -> None:
    owner = tenant_a.user("owner")
    original = manual(tenant_a, "6100", "1000", 1_234)
    reversal = ledger.reverse_entry(entry=original, actor=owner, memo="Wrong account")
    assert reversal.source == EntrySource.REVERSAL and reversal.reverses_id == original.id
    assert reversal.entry_date == original.entry_date
    swapped = {x.account_id: (int(x.debit), int(x.credit)) for x in sel.entry_lines(reversal)}
    for ln in sel.entry_lines(original):
        assert swapped[ln.account_id] == (int(ln.credit), int(ln.debit))
    tb = sel.trial_balance([tenant_a.location], D)
    assert all(r.debit == 0 and r.credit == 0 for r in tb.rows)
    assert JournalEntry.objects.filter(pk=original.pk).exists()
    assert AuditEntry.objects.filter(action="accounting.entry_reversed").exists()


@freeze_time(LATER)
def test_fin06_reversing_twice_returns_the_first_reversal(tenant_a) -> None:
    owner = tenant_a.user("owner")
    original = manual(tenant_a, "6100", "1000", 500)
    first = ledger.reverse_entry(entry=original, actor=owner, memo="Oops")
    second = ledger.reverse_entry(entry=original, actor=owner, memo="Oops again")
    assert second.pk == first.pk and JournalEntry.objects.count() == 2


@freeze_time(LATER)
def test_fin06_a_reversal_cannot_itself_be_reversed(tenant_a) -> None:
    owner = tenant_a.user("owner")
    reversal = ledger.reverse_entry(
        entry=manual(tenant_a, "6100", "1000", 500), actor=owner, memo="Oops"
    )
    with pytest.raises(errors.InvalidTransition) as exc:
        ledger.reverse_entry(entry=reversal, actor=owner, memo="Undo the undo")
    assert exc.value.code == "reversal_of_reversal"


@freeze_time(LATER)
def test_fin06_reversal_requires_a_reason(tenant_a) -> None:
    with pytest.raises(errors.ValidationError):
        ledger.reverse_entry(
            entry=manual(tenant_a, "6100", "1000", 5), actor=tenant_a.user("owner"), memo=""
        )


@freeze_time(LATER)
def test_fin06_rows_are_append_only_in_python_and_in_the_database(tenant_a) -> None:
    entry = manual(tenant_a, "6100", "1000", 500)
    line = JournalLine.objects.filter(entry=entry).first()
    assert line is not None
    entry.memo = "tampered"
    with pytest.raises(PermissionError):
        entry.save()
    with pytest.raises(PermissionError):
        line.delete()
    # The trigger also stops writes that bypass the model layer.
    with pytest.raises(Exception, match="append-only"), transaction.atomic():
        JournalLine.objects.filter(pk=line.pk).update(debit=1)
    with pytest.raises(Exception, match="append-only"), transaction.atomic():
        JournalEntry.objects.filter(pk=entry.pk).update(memo="x")


@freeze_time(LATER)
def test_fin06_database_refuses_an_unbalanced_entry_even_around_the_service(tenant_a) -> None:
    accounts = chart(tenant_a)
    with pytest.raises(ProgrammingError, match="does not balance"), transaction.atomic():
        e = JournalEntry.objects.create(
            organization=tenant_a.org,
            location=tenant_a.location,
            entry_date=D,
            source=EntrySource.MANUAL,
            reference="raw",
            total=100,
        )
        JournalLine.objects.create(
            organization=tenant_a.org,
            location=tenant_a.location,
            entry=e,
            account=accounts["1000"],
            debit=100,
        )
        connection.check_constraints()  # run the deferred balance trigger now


@freeze_time(LATER)
def test_fin06_database_refuses_negative_and_two_sided_lines(tenant_a) -> None:
    accounts = chart(tenant_a)
    e = manual(tenant_a, "6100", "1000", 100)
    for debit, credit in ((-5, 0), (5, 5), (0, 0)):
        with pytest.raises(IntegrityError), transaction.atomic():
            JournalLine.objects.create(
                organization=tenant_a.org,
                location=tenant_a.location,
                entry=e,
                account=accounts["1000"],
                debit=debit,
                credit=credit,
            )


@freeze_time(LATER)
def test_fin06_locked_period_refuses_posting_on_or_before_the_lock(tenant_a) -> None:
    owner = tenant_a.user("owner")
    ledger.lock_period(location=tenant_a.location, through=D, actor=owner)
    with pytest.raises(ledger.PeriodLocked) as exc:
        manual(tenant_a, "6100", "1000", 100, day=D)
    assert exc.value.code == "period_locked" and DAY in exc.value.message
    with pytest.raises(ledger.PeriodLocked):
        manual(tenant_a, "6100", "1000", 100, day=date(2026, 10, 4))
    assert JournalEntry.objects.count() == 0
    ok = manual(tenant_a, "6100", "1000", 100, day=date(2026, 10, 6))  # after the lock
    assert ok.entry_date == date(2026, 10, 6)


@freeze_time(LATER)
def test_fin06_reversal_into_a_locked_period_needs_a_later_date(tenant_a) -> None:
    owner = tenant_a.user("owner")
    original = manual(tenant_a, "6100", "1000", 900)
    ledger.lock_period(location=tenant_a.location, through=D, actor=owner)
    with pytest.raises(ledger.PeriodLocked):
        ledger.reverse_entry(entry=original, actor=owner, memo="Late fix")
    fix = ledger.reverse_entry(
        entry=original, actor=owner, memo="Late fix", entry_date=date(2026, 10, 6)
    )
    assert fix.entry_date == date(2026, 10, 6)


@freeze_time(LATER)
def test_fin06_lock_moves_forward_only_and_unlock_reopens(tenant_a) -> None:
    owner = tenant_a.user("owner")
    loc = tenant_a.location
    lock = ledger.lock_period(location=loc, through=date(2026, 10, 3), actor=owner)
    assert lock.locked_through == date(2026, 10, 3)
    with pytest.raises(errors.ValidationError):
        ledger.lock_period(location=loc, through=date(2026, 10, 2), actor=owner)
    moved = ledger.lock_period(location=loc, through=D, actor=owner)
    assert moved.pk == lock.pk and PeriodLock.objects.count() == 1
    back = ledger.unlock_period(location=loc, actor=owner, through=date(2026, 10, 3))
    assert back is not None and back.locked_through == date(2026, 10, 3)
    with pytest.raises(errors.ValidationError):  # not earlier than the current lock
        ledger.unlock_period(location=loc, actor=owner, through=date(2026, 10, 4))
    assert ledger.unlock_period(location=loc, actor=owner) is None
    assert sel.locked_through(loc) is None
    manual(tenant_a, "6100", "1000", 100, day=D)  # open again
    actions = list(AuditEntry.objects.order_by("created_at").values_list("action", flat=True))
    assert actions.count("accounting.period_locked") == 2
    assert actions.count("accounting.period_unlocked") == 2


@freeze_time(LATER)
def test_fin06_cannot_lock_a_day_that_is_not_over(tenant_a) -> None:
    with pytest.raises(errors.ValidationError):
        ledger.lock_period(
            location=tenant_a.location, through=date(2026, 10, 6), actor=tenant_a.user("owner")
        )


@freeze_time(LATER)
def test_fin06_lock_is_per_location(tenant_a) -> None:
    from apps.tenancy import services as tenancy

    other = tenancy.create_location(brand=tenant_a.location.brand, name="Second", slug="second")
    ledger.lock_period(location=tenant_a.location, through=D, actor=tenant_a.user("owner"))
    assert manual(tenant_a, "6100", "1000", 100, day=D, location=other).location_id == other.id
