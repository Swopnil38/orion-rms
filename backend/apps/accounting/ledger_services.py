"""The in-house double-entry ledger (FIN-06): chart of accounts, posting, reversal, period locks.

Rules every posting obeys, whatever its source:

* an entry has at least two lines, each with exactly one positive side, and sum(debit) ==
  sum(credit) (also enforced by a deferred database trigger);
* nothing is posted on or before the location's ``locked_through`` date;
* ``reference`` is an idempotency key unique per location: posting the same reference again
  returns the entry already booked;
* rows are append-only. A mistake is fixed by a reversing entry.

Postings and period changes at one location are serialised with a transaction-scoped advisory
lock, so a post cannot slip in while a period is being locked and two workers cannot book the
same day twice.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.core import errors
from apps.core.time import business_day
from apps.finance import selectors as finance
from apps.tenancy import selectors as tenancy

from . import chart, journal
from . import ledger_selectors as sel
from .models import (
    Account,
    AccountType,
    EntrySource,
    JournalEntry,
    JournalLine,
    PeriodLock,
)
from .services import check_day_closed

logger = logging.getLogger(__name__)

CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-]{0,19}$")
MAX_LINES = 200
CATCH_UP_DAYS = 7


class PeriodLocked(errors.BusinessRuleViolation):
    code = "period_locked"
    default_message = "That period is locked. Pick a later date."


class UnbalancedEntry(errors.ValidationError):
    code = "unbalanced_entry"
    default_message = "Debits and credits must be equal."


@dataclass(frozen=True)
class LineSpec:
    account: Account
    debit: int
    credit: int
    memo: str = ""


def _advisory_lock(name: str) -> None:
    """Hold a transaction-scoped Postgres advisory lock named ``name``."""
    with connection.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [name])


def _audit(
    *,
    org_id: Any,
    location_id: Any = None,
    actor: Any,
    action: str,
    object_type: str,
    object_id: Any,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    audit.record(
        organization_id=org_id,
        location_id=location_id,
        actor_id=getattr(actor, "pk", None),
        action=action,
        object_type=object_type,
        object_id=str(object_id),
        before=before,
        after=after,
    )


# --- Chart of accounts ---------------------------------------------------------------------------


def seed_default_chart(*, organization: Any, actor: Any = None) -> list[Account]:
    """Create any default account the organization does not have yet (by code or system key).
    Safe to run again; accounts a person renamed or retyped are left alone."""
    created: list[Account] = []
    with transaction.atomic():
        _advisory_lock(f"chart:{organization.id}")
        have_codes = set(sel.accounts(organization).values_list("code", flat=True))
        have_keys = set(
            sel.accounts(organization).exclude(system_key="").values_list("system_key", flat=True)
        )
        for spec in chart.DEFAULT_CHART:
            if spec.code in have_codes or (spec.system_key and spec.system_key in have_keys):
                continue
            created.append(
                Account.objects.create(
                    organization=organization,
                    created_by=actor if getattr(actor, "pk", None) else None,
                    code=spec.code,
                    name=spec.name,
                    type=spec.type,
                    system_key=spec.system_key,
                )
            )
        if created:
            _audit(
                org_id=organization.id,
                actor=actor,
                action="accounting.chart_seeded",
                object_type="chart_of_accounts",
                object_id=organization.id,
                after={"accounts": len(created)},
            )
    return created


def ensure_chart(*, organization: Any) -> None:
    """Create the default chart lazily for an organization that has no accounts yet."""
    if not sel.has_chart(organization):
        seed_default_chart(organization=organization)


def _validate_code_name(code: str, name: str) -> tuple[str, str]:
    code, name = code.strip(), name.strip()
    problems: dict[str, list[str]] = {}
    if not CODE_RE.match(code):
        problems["code"] = ["Use up to 20 letters, digits, dots or dashes."]
    if not name or len(name) > 120:
        problems["name"] = ["Enter a name of up to 120 characters."]
    if problems:
        raise errors.ValidationError(fields=problems)
    return code, name


def create_account(
    *, organization: Any, code: str, name: str, type: str, actor: Any, system_key: str = ""
) -> Account:
    code, name = _validate_code_name(code, name)
    if type not in AccountType.values:
        raise errors.ValidationError(fields={"type": ["Unknown account type."]})
    if system_key and not chart.is_valid_system_key(system_key):
        raise errors.ValidationError(fields={"system_key": ["Unknown ledger key."]})
    ensure_chart(organization=organization)
    with transaction.atomic():
        _advisory_lock(f"chart:{organization.id}")
        problems: dict[str, list[str]] = {}
        if sel.accounts(organization).filter(code=code).exists():
            problems["code"] = ["This code is already used."]
        if system_key and sel.accounts(organization).filter(system_key=system_key).exists():
            problems["system_key"] = ["Another account already receives this ledger key."]
        if problems:
            raise errors.ValidationError(fields=problems)
        account = Account.objects.create(
            organization=organization,
            created_by=actor if getattr(actor, "pk", None) else None,
            code=code,
            name=name,
            type=type,
            system_key=system_key,
        )
        _audit(
            org_id=organization.id,
            actor=actor,
            action="accounting.account_created",
            object_type="account",
            object_id=account.id,
            after={"code": code, "name": name, "type": type, "system_key": system_key},
        )
    return account


def rename_account(*, account: Account, name: str, actor: Any) -> Account:
    _, name = _validate_code_name(account.code, name)
    with transaction.atomic():
        account = Account.objects.select_for_update().get(pk=account.pk)
        before = {"name": account.name}
        account.name = name
        account.save(update_fields=["name", "updated_at"])
        _audit(
            org_id=account.organization_id,
            actor=actor,
            action="accounting.account_renamed",
            object_type="account",
            object_id=account.id,
            before=before,
            after={"name": name},
        )
    return account


def set_account_active(*, account: Account, active: bool, actor: Any) -> Account:
    """Deactivate (hide from posting) or reactivate an account. An account that auto-posting
    relies on, or that still carries a balance, cannot be deactivated."""
    with transaction.atomic():
        account = Account.objects.select_for_update().get(pk=account.pk)
        if account.is_active == active:
            return account
        if not active:
            if account.system_key:
                raise errors.BusinessRuleViolation(
                    "Automatic postings use this account. Give its ledger key to another "
                    "account first.",
                    code="account_in_use",
                )
            if sel.account_balance(account.organization, account) != 0:
                raise errors.BusinessRuleViolation(
                    "This account still has a balance. Move it to another account first.",
                    code="account_has_balance",
                )
        account.is_active = active
        account.save(update_fields=["is_active", "updated_at"])
        _audit(
            org_id=account.organization_id,
            actor=actor,
            action="accounting.account_activated" if active else "accounting.account_deactivated",
            object_type="account",
            object_id=account.id,
            after={"is_active": active},
        )
    return account


def _category_account(organization: Any, key: str) -> Account | None:
    """The sales account for ``sales:<category>``, created on demand (4010..4089)."""
    existing = sel.account_keys(organization).get(key)
    if existing is not None:
        return existing
    with transaction.atomic():
        _advisory_lock(f"chart:{organization.id}")
        existing = sel.account_keys(organization).get(key)
        if existing is not None:
            return existing
        used = set(sel.accounts(organization).values_list("code", flat=True))
        for number in range(chart.CATEGORY_SALES_FIRST, chart.CATEGORY_SALES_LAST + 1):
            if str(number) not in used:
                return Account.objects.create(
                    organization=organization,
                    code=str(number),
                    name=f"Sales: {key.removeprefix(journal.SALES_PREFIX)}"[:120],
                    type=AccountType.REVENUE,
                    system_key=key,
                )
    return None  # chart range full: the fallback sales account takes it


# --- Posting -------------------------------------------------------------------------------------


def _int_amount(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise errors.ValidationError(fields={field: ["Enter an amount in minor units (integer)."]})
    return value


def _check_open(location: Any, entry_date: date) -> None:
    through = sel.locked_through(location)
    if through is not None and entry_date <= through:
        raise PeriodLocked(
            f"The books are locked through {through.isoformat()}. "
            "Post on a later date, or ask an owner to unlock the period.",
            fields={"entry_date": [f"Locked through {through.isoformat()}."]},
        )


def _validate_specs(specs: Sequence[LineSpec]) -> int:
    if len(specs) < 2:
        raise errors.ValidationError(
            "An entry needs at least two lines.", fields={"lines": ["Add at least two lines."]}
        )
    if len(specs) > MAX_LINES:
        raise errors.ValidationError(fields={"lines": [f"At most {MAX_LINES} lines."]})
    for i, spec in enumerate(specs):
        field = f"lines[{i}]"
        if spec.debit < 0 or spec.credit < 0:
            raise errors.ValidationError(fields={field: ["Amounts cannot be negative."]})
        if (spec.debit > 0) == (spec.credit > 0):
            raise errors.ValidationError(
                fields={field: ["Give either a debit or a credit above zero, not both or neither."]}
            )
    debit = sum(s.debit for s in specs)
    credit = sum(s.credit for s in specs)
    if debit != credit:
        raise UnbalancedEntry(
            f"Debits ({debit}) and credits ({credit}) must be equal.",
            fields={"lines": [f"Debits {debit} and credits {credit} differ."]},
        )
    return debit


def post_entry(
    *,
    location: Any,
    entry_date: date,
    source: str,
    reference: str,
    memo: str,
    lines: Sequence[LineSpec],
    actor: Any,
    source_ref: str = "",
    reverses: JournalEntry | None = None,
) -> tuple[JournalEntry, bool]:
    """Book one balanced entry. Returns ``(entry, created)``; a reference already booked at this
    location returns the existing entry with ``created=False`` and changes nothing."""
    if not reference or len(reference) > 200:
        raise errors.ValidationError(fields={"reference": ["Use 1 to 200 characters."]})
    org = location.organization
    with transaction.atomic():
        _advisory_lock(f"ledger:{location.id}")
        existing = sel.entry_by_reference(location, reference)
        if existing is not None:
            return existing, False
        total = _validate_specs(lines)
        _check_open(location, entry_date)
        for spec in lines:
            if spec.account.organization_id != location.organization_id:
                raise errors.NotFound()
            if not spec.account.is_active and source != EntrySource.REVERSAL:
                raise errors.ValidationError(
                    fields={"lines": [f"Account {spec.account.code} is inactive."]}
                )
        try:
            with transaction.atomic():
                entry = JournalEntry.objects.create(
                    organization=org,
                    location=location,
                    created_by=actor if getattr(actor, "pk", None) else None,
                    entry_date=entry_date,
                    source=source,
                    reference=reference,
                    source_ref=source_ref,
                    memo=memo[:300],
                    total=total,
                    reverses=reverses,
                )
        except IntegrityError:  # lost a race that the advisory lock should already prevent
            winner = sel.entry_by_reference(location, reference)
            if winner is None:
                raise
            return winner, False
        JournalLine.objects.bulk_create(
            [
                JournalLine(
                    organization=org,
                    location=location,
                    created_by=entry.created_by,
                    entry=entry,
                    account=s.account,
                    debit=s.debit,
                    credit=s.credit,
                    memo=s.memo[:300],
                )
                for s in lines
            ]
        )
    return entry, True


def _entry_view(entry: JournalEntry) -> dict[str, Any]:
    return {
        "entry_date": entry.entry_date.isoformat(),
        "source": entry.source,
        "reference": entry.reference,
        "total": int(entry.total),
    }


def post_manual_entry(
    *,
    location: Any,
    entry_date: date,
    lines: Sequence[Mapping[str, Any]],
    memo: str,
    actor: Any,
    reference: str | None = None,
) -> JournalEntry:
    """A hand-written journal entry. ``lines`` are ``{"account_id", "debit", "credit", "memo"}``
    in integer minor units. Posting the same ``reference`` again returns the first entry."""
    memo = (memo or "").strip()
    if not memo:
        raise errors.ValidationError(fields={"memo": ["Say what this entry is for."]})
    if entry_date > business_day(location, timezone.now()):
        raise errors.ValidationError(fields={"entry_date": ["Pick today or an earlier day."]})
    ensure_chart(organization=location.organization)
    specs: list[LineSpec] = []
    for i, raw in enumerate(lines):
        account = _line_account(location, raw.get("account_id"), i)
        specs.append(
            LineSpec(
                account=account,
                debit=_int_amount(raw.get("debit", 0), f"lines[{i}].debit"),
                credit=_int_amount(raw.get("credit", 0), f"lines[{i}].credit"),
                memo=str(raw.get("memo") or ""),
            )
        )
    entry, created = post_entry(
        location=location,
        entry_date=entry_date,
        source=EntrySource.MANUAL,
        reference=reference or f"manual:{uuid.uuid4()}",
        memo=memo,
        lines=specs,
        actor=actor,
    )
    if created:
        _audit(
            org_id=location.organization_id,
            location_id=location.id,
            actor=actor,
            action="accounting.entry_posted",
            object_type="journal_entry",
            object_id=entry.id,
            after=_entry_view(entry),
        )
    return entry


def _line_account(location: Any, account_id: Any, index: int) -> Account:
    try:
        key = uuid.UUID(str(account_id))
    except ValueError:
        raise errors.ValidationError(
            fields={f"lines[{index}].account_id": ["Pick an account."]}
        ) from None
    account = Account.objects.filter(organization_id=location.organization_id, pk=key).first()
    if account is None:
        raise errors.ValidationError(fields={f"lines[{index}].account_id": ["Unknown account."]})
    return account


def reverse_entry(
    *, entry: JournalEntry, actor: Any, memo: str, entry_date: date | None = None
) -> JournalEntry:
    """Book a new entry with every line swapped. The original stays; it is now cancelled out.
    Dated like the original unless ``entry_date`` is given (use it when that period is locked).
    Reversing twice returns the first reversal."""
    memo = (memo or "").strip()
    if not memo:
        raise errors.ValidationError(fields={"memo": ["Say why this entry is reversed."]})
    location = entry.location
    with transaction.atomic():
        _advisory_lock(f"ledger:{location.id}")
        entry = sel.get_entry(location, entry.id, lock=True)
        done = sel.reversal_of(entry)
        if done is not None:
            return done
        if entry.source == EntrySource.REVERSAL:
            raise errors.InvalidTransition(
                "A reversal cannot be reversed. Post a new entry instead.",
                code="reversal_of_reversal",
            )
        originals = list(sel.entry_lines(entry))
        specs = [
            LineSpec(account=ln.account, debit=int(ln.credit), credit=int(ln.debit), memo=ln.memo)
            for ln in originals
        ]
        reversal, created = post_entry(
            location=location,
            entry_date=entry_date or entry.entry_date,
            source=EntrySource.REVERSAL,
            reference=f"reversal:{entry.id}",
            memo=f"Reversal of {entry.reference}: {memo}",
            lines=specs,
            actor=actor,
            source_ref=entry.source_ref,
            reverses=entry,
        )
        if created:
            _audit(
                org_id=entry.organization_id,
                location_id=location.id,
                actor=actor,
                action="accounting.entry_reversed",
                object_type="journal_entry",
                object_id=entry.id,
                before=_entry_view(entry),
                after={"reversal_id": str(reversal.id), **_entry_view(reversal)},
            )
    return reversal


# --- Daily sales ---------------------------------------------------------------------------------


def post_day(*, location: Any, day: date, actor: Any = None) -> JournalEntry | None:
    """Post the closed business day's sales journal (built exactly like the external sync's)
    as one balanced entry, reference ``day:<location>:<date>``. Idempotent: a day already
    posted is returned untouched. A day with nothing to book returns ``None``."""
    reference = f"day:{location.id}:{day.isoformat()}"
    existing = sel.entry_by_reference(location, reference)
    if existing is not None:
        return existing
    org = location.organization
    ensure_chart(organization=org)
    built = journal.build(location, day)
    check_day_closed(location, day, built)
    if not built.lines:
        return None
    keys = sel.account_keys(org)
    specs: list[LineSpec] = []
    for ln in built.lines:
        account = sel.resolve_key(keys, ln.key)
        if ln.key.startswith(journal.SALES_PREFIX) and ln.key != journal.SALES_DEFAULT:
            account = keys.get(ln.key) or _category_account(org, ln.key) or account
        if account is None or not account.is_active:
            raise errors.BusinessRuleViolation(
                f"No active account receives '{ln.key}'. Give one that ledger key.",
                code="unmapped_key",
            )
        specs.append(LineSpec(account, ln.debit, ln.credit, ln.description))
    entry, created = post_entry(
        location=location,
        entry_date=day,
        source=EntrySource.DAILY_SALES,
        reference=reference,
        memo=f"Daily sales, {location.name}, {day.isoformat()}",
        lines=specs,
        actor=actor,
    )
    if created:
        _audit(
            org_id=location.organization_id,
            location_id=location.id,
            actor=actor,
            action="accounting.day_posted",
            object_type="journal_entry",
            object_id=entry.id,
            after={**_entry_view(entry), "summary": built.summary},
        )
    return entry


def post_closed_days(*, now: Any = None) -> int:
    """Beat: post every closed business day that has no entry yet, per location. Looks back from
    yesterday to the day after the last posted day (at most a week). Returns entries posted."""
    now = now or timezone.now()
    posted = 0
    for location in tenancy.all_locations():
        yesterday = business_day(location, now) - timedelta(days=1)
        last = sel.last_daily_sales_day(location)
        first = max(
            (last + timedelta(days=1)) if last else yesterday,
            yesterday - timedelta(days=CATCH_UP_DAYS - 1),
        )
        day = first
        while day <= yesterday:
            through = sel.locked_through(location)
            reference = f"day:{location.id}:{day.isoformat()}"
            if (through is None or day > through) and sel.entry_by_reference(
                location, reference
            ) is None:
                try:
                    if post_day(location=location, day=day) is not None:
                        posted += 1
                except errors.DomainError:
                    logger.info(
                        "ledger day not posted",
                        extra={"location_id": str(location.id), "day": day.isoformat()},
                    )
            day += timedelta(days=1)
    return posted


# --- Operating expenses (from finance events) ----------------------------------------------------


def _open_date(location: Any, wanted: date) -> tuple[date, str]:
    """Automatic postings never fail on a locked period: they land on the first open day."""
    through = sel.locked_through(location)
    if through is not None and wanted <= through:
        return through + timedelta(days=1), f" (dated {wanted.isoformat()}, period locked)"
    return wanted, ""


def post_expense(
    *,
    location: Any,
    expense_id: Any,
    category: str,
    amount: int,
    period_start: date,
    note: str,
    event_id: Any,
    actor: Any = None,
) -> JournalEntry | None:
    """Dr the category's expense account / Cr cash, dated at the start of the expense period.
    An edit reverses the expense's previous entry first. ``event_id`` makes redelivery safe."""
    org = location.organization
    ensure_chart(organization=org)
    keys = sel.account_keys(org)
    expense_account = keys.get(f"{chart.EXPENSE_PREFIX}{category}") or keys.get("expense:other")
    cash = keys.get("tender:cash")
    if expense_account is None or cash is None or amount <= 0:
        raise errors.BusinessRuleViolation(
            "The expense and cash accounts are not set up.", code="unmapped_key"
        )
    reference = f"expense:{expense_id}:{event_id}"
    with transaction.atomic():
        _advisory_lock(f"expense:{expense_id}")
        if sel.entry_by_reference(location, reference) is not None:
            return sel.entry_by_reference(location, reference)
        previous = sel.live_expense_entry(location, expense_id)
        if previous is not None:
            _reverse_expense_entry(previous, actor=actor, why="Expense edited")
        entry_date, suffix = _open_date(location, period_start)
        entry, created = post_entry(
            location=location,
            entry_date=entry_date,
            source=EntrySource.EXPENSE,
            reference=reference,
            memo=(f"{expense_account.name}: {note}" if note else expense_account.name) + suffix,
            lines=[
                LineSpec(expense_account, amount, 0, note),
                LineSpec(cash, 0, amount, note),
            ],
            actor=actor,
            source_ref=str(expense_id),
        )
        if created:
            _audit(
                org_id=location.organization_id,
                location_id=location.id,
                actor=actor,
                action="accounting.expense_posted",
                object_type="journal_entry",
                object_id=entry.id,
                after=_entry_view(entry),
            )
    return entry


def post_missing_expenses() -> int:
    """Beat catch-up: book any live expense that has no ledger entry (its event handler failed
    or ran before the ledger existed). Returns entries posted."""
    posted = 0
    for location in tenancy.all_locations():
        done = sel.posted_expense_ids(location)
        for expense in finance.expenses(location):
            if str(expense.id) in done:
                continue
            try:
                post_expense(
                    location=location,
                    expense_id=expense.id,
                    category=expense.category,
                    amount=int(expense.amount),
                    period_start=expense.period_start,
                    note=expense.note,
                    event_id="catchup",
                )
                posted += 1
            except errors.DomainError:
                logger.info("expense not posted", extra={"expense_id": str(expense.id)})
    return posted


def _reverse_expense_entry(entry: JournalEntry, *, actor: Any, why: str) -> JournalEntry:
    location = entry.location
    wanted, suffix = _open_date(location, entry.entry_date)
    return reverse_entry(
        entry=entry,
        actor=actor,
        memo=why + suffix,
        entry_date=wanted if wanted != entry.entry_date else None,
    )


def void_expense_entry(*, location: Any, expense_id: Any, actor: Any = None) -> JournalEntry | None:
    """Reverse the expense's live entry (the expense was voided). No entry: nothing to do."""
    with transaction.atomic():
        _advisory_lock(f"expense:{expense_id}")
        live = sel.live_expense_entry(location, expense_id)
        if live is None:
            return None
        return _reverse_expense_entry(live, actor=actor, why="Expense voided")


# --- Period locks --------------------------------------------------------------------------------


def lock_period(*, location: Any, through: date, actor: Any) -> PeriodLock:
    """Close the books through ``through`` (a day that is over). Only moves the lock forward."""
    if through >= business_day(location, timezone.now()):
        raise errors.ValidationError(fields={"through": ["Lock only days that are over."]})
    with transaction.atomic():
        _advisory_lock(f"ledger:{location.id}")
        lock = sel.period_lock(location)
        if lock is not None and through <= lock.locked_through:
            raise errors.ValidationError(
                fields={"through": [f"Already locked through {lock.locked_through.isoformat()}."]}
            )
        before = {"locked_through": lock.locked_through.isoformat()} if lock else None
        if lock is None:
            lock = PeriodLock.objects.create(
                organization=location.organization,
                location=location,
                created_by=actor if getattr(actor, "pk", None) else None,
                locked_through=through,
            )
        else:
            lock.locked_through = through
            lock.save(update_fields=["locked_through", "updated_at"])
        _audit(
            org_id=location.organization_id,
            location_id=location.id,
            actor=actor,
            action="accounting.period_locked",
            object_type="period_lock",
            object_id=lock.id,
            before=before,
            after={"locked_through": through.isoformat()},
        )
    return lock


def unlock_period(*, location: Any, actor: Any, through: date | None = None) -> PeriodLock | None:
    """Reopen the books: back to ``through`` (an earlier date), or fully when omitted."""
    with transaction.atomic():
        _advisory_lock(f"ledger:{location.id}")
        lock = sel.period_lock(location)
        if lock is None:
            return None
        if through is not None and through >= lock.locked_through:
            raise errors.ValidationError(
                fields={"through": ["Pick a date before the current lock."]}
            )
        before = {"locked_through": lock.locked_through.isoformat()}
        object_id = lock.id
        if through is None:
            lock.delete()
            result = None
        else:
            lock.locked_through = through
            lock.save(update_fields=["locked_through", "updated_at"])
            result = lock
        _audit(
            org_id=location.organization_id,
            location_id=location.id,
            actor=actor,
            action="accounting.period_unlocked",
            object_type="period_lock",
            object_id=object_id,
            before=before,
            after={"locked_through": through.isoformat() if through else None},
        )
    return result
