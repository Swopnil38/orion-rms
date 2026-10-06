"""Reads for the in-house ledger (FIN-06): chart, entries and the four financial reports.

Every query is scoped by organization and location. Reports take a list of locations of one
organization, so a single-location report and an organization roll-up are the same code. All
amounts are integer minor units.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

from django.db.models import Count, F, Q, QuerySet, Sum, Window
from django.db.models.functions import Coalesce

from apps.core import errors
from apps.core.lookups import get_or_404

from . import chart, journal
from .models import Account, AccountType, EntrySource, JournalEntry, JournalLine, PeriodLock

MAX_PAGE_SIZE = 200
MAX_EXPORT_ROWS = 50_000
DEBIT_NORMAL = {AccountType.ASSET, AccountType.EXPENSE}


# --- Chart of accounts ---------------------------------------------------------------------------


def accounts(org: Any, *, include_inactive: bool = True) -> QuerySet[Account]:
    qs = Account.objects.filter(organization=org)
    if not include_inactive:
        qs = qs.filter(is_active=True)
    return qs.order_by("code")


def has_chart(org: Any) -> bool:
    return Account.objects.filter(organization=org).exists()


def get_account(org: Any, account_id: UUID | str) -> Account:
    return get_or_404(Account.objects.filter(organization=org), account_id)


def account_for_key(org: Any, key: str) -> Account | None:
    """The account a ledger key posts to: its own, else the fallback sales account for any
    ``sales:<category>`` key."""
    by_key = {
        a.system_key: a for a in Account.objects.filter(organization=org).exclude(system_key="")
    }
    found = by_key.get(key)
    if found is None and key.startswith(journal.SALES_PREFIX):
        found = by_key.get(journal.SALES_DEFAULT)
    return found


def account_keys(org: Any) -> dict[str, Account]:
    return {
        a.system_key: a for a in Account.objects.filter(organization=org).exclude(system_key="")
    }


def resolve_key(keys: dict[str, Account], key: str) -> Account | None:
    found = keys.get(key)
    if found is None and key.startswith(journal.SALES_PREFIX):
        found = keys.get(journal.SALES_DEFAULT)
    return found


def account_activity(org: Any, account: Account) -> int:
    """How many ledger lines touch ``account`` (an account with any cannot change type)."""
    return JournalLine.objects.filter(organization_id=org.id, account=account).count()


def account_balance(org: Any, account: Account) -> int:
    """Signed balance on the account's normal side, across every location."""
    agg = JournalLine.objects.filter(organization_id=org.id, account=account).aggregate(
        d=Coalesce(Sum("debit"), 0), c=Coalesce(Sum("credit"), 0)
    )
    return _normal_balance(account.type, int(agg["d"]), int(agg["c"]))


def _normal_balance(type_: str, debit: int, credit: int) -> int:
    return debit - credit if type_ in DEBIT_NORMAL else credit - debit


# --- Period locks and entries --------------------------------------------------------------------


def period_lock(location: Any) -> PeriodLock | None:
    return PeriodLock.objects.filter(
        organization_id=location.organization_id, location=location
    ).first()


def locked_through(location: Any) -> date | None:
    lock = period_lock(location)
    return lock.locked_through if lock else None


def _entries(location: Any) -> QuerySet[JournalEntry]:
    return JournalEntry.objects.filter(organization_id=location.organization_id, location=location)


def entries(
    location: Any,
    *,
    start: date | None = None,
    end: date | None = None,
    source: str | None = None,
) -> QuerySet[JournalEntry]:
    qs = _entries(location).select_related("created_by").annotate(line_count=Count("lines"))
    if start:
        qs = qs.filter(entry_date__gte=start)
    if end:
        qs = qs.filter(entry_date__lte=end)
    if source:
        qs = qs.filter(source=source)
    return qs.order_by("-entry_date", "-created_at", "-id")


def get_entry(location: Any, entry_id: UUID | str, *, lock: bool = False) -> JournalEntry:
    qs = _entries(location).select_related("created_by", "location")
    if lock:
        qs = qs.select_for_update(of=("self",))
    return get_or_404(qs, entry_id)


def entry_lines(entry: JournalEntry) -> QuerySet[JournalLine]:
    return JournalLine.objects.filter(entry=entry).select_related("account").order_by("id")


def entry_by_reference(location: Any, reference: str) -> JournalEntry | None:
    return _entries(location).filter(reference=reference).first()


def reversal_of(entry: JournalEntry) -> JournalEntry | None:
    return JournalEntry.objects.filter(reverses=entry).first()


def reversed_entry_ids(location: Any, entry_ids: Sequence[UUID]) -> set[UUID]:
    return set(
        _entries(location)
        .filter(reverses_id__in=list(entry_ids))
        .values_list("reverses_id", flat=True)
    )


def live_expense_entry(location: Any, expense_id: UUID | str) -> JournalEntry | None:
    """The newest expense entry for ``expense_id`` that has not been reversed."""
    return (
        _entries(location)
        .filter(source=EntrySource.EXPENSE, source_ref=str(expense_id), reversed_by__isnull=True)
        .order_by("-created_at", "-id")
        .first()
    )


def posted_expense_ids(location: Any) -> set[str]:
    """Expense ids that have a live (unreversed) ledger entry."""
    return set(
        _entries(location)
        .filter(source=EntrySource.EXPENSE, reversed_by__isnull=True)
        .values_list("source_ref", flat=True)
    )


def last_daily_sales_day(location: Any) -> date | None:
    row = (
        _entries(location)
        .filter(source=EntrySource.DAILY_SALES)
        .order_by("-entry_date")
        .values_list("entry_date", flat=True)
        .first()
    )
    return row


# --- Reports -------------------------------------------------------------------------------------


def _scope(locations: Sequence[Any]) -> tuple[Any, str, Q]:
    if not locations:
        raise errors.ValidationError("Pick at least one location.")
    org_id = locations[0].organization_id
    if any(loc.organization_id != org_id for loc in locations):
        raise errors.PermissionDenied()
    return org_id, locations[0].currency, Q(organization_id=org_id, location__in=list(locations))


def _totals(
    locations: Sequence[Any], *, start: date | None = None, through: date | None = None
) -> tuple[dict[UUID, tuple[int, int]], dict[UUID, Account], str]:
    org_id, currency, scope = _scope(locations)
    qs = JournalLine.objects.filter(scope)
    if start is not None:
        qs = qs.filter(entry__entry_date__gte=start)
    if through is not None:
        qs = qs.filter(entry__entry_date__lte=through)
    sums = {
        row["account_id"]: (int(row["d"]), int(row["c"]))
        for row in qs.values("account_id").annotate(d=Sum("debit"), c=Sum("credit"))
    }
    accts = {a.id: a for a in Account.objects.filter(organization_id=org_id, id__in=list(sums))}
    return sums, accts, currency


@dataclass
class TrialBalanceRow:
    account_id: UUID
    code: str
    name: str
    type: str
    debit: int
    credit: int


@dataclass
class TrialBalance:
    as_of: date
    currency: str
    rows: list[TrialBalanceRow]
    total_debit: int
    total_credit: int

    @property
    def balanced(self) -> bool:
        return self.total_debit == self.total_credit


def trial_balance(locations: Sequence[Any], as_of: date) -> TrialBalance:
    """Each account's net balance in its debit or credit column, as of the end of ``as_of``."""
    sums, accts, currency = _totals(locations, through=as_of)
    rows = []
    for account_id, (debit, credit) in sums.items():
        a = accts[account_id]
        net = debit - credit
        rows.append(
            TrialBalanceRow(
                account_id=a.id,
                code=a.code,
                name=a.name,
                type=a.type,
                debit=net if net > 0 else 0,
                credit=-net if net < 0 else 0,
            )
        )
    rows.sort(key=lambda r: r.code)
    return TrialBalance(
        as_of=as_of,
        currency=currency,
        rows=rows,
        total_debit=sum(r.debit for r in rows),
        total_credit=sum(r.credit for r in rows),
    )


@dataclass
class AmountRow:
    account_id: UUID
    code: str
    name: str
    amount: int


def _rows(
    sums: dict[UUID, tuple[int, int]], accts: dict[UUID, Account], pick: Any, *, credit_normal: bool
) -> list[AmountRow]:
    out = []
    for account_id, (debit, credit) in sums.items():
        a = accts[account_id]
        if not pick(a):
            continue
        amount = credit - debit if credit_normal else debit - credit
        out.append(AmountRow(a.id, a.code, a.name, amount))
    return sorted(out, key=lambda r: r.code)


@dataclass
class ProfitLoss:
    start: date
    end: date
    currency: str
    revenue: list[AmountRow]
    total_revenue: int
    cogs: list[AmountRow]
    total_cogs: int
    gross_profit: int
    expenses: list[AmountRow]
    total_expenses: int
    net_income: int


def profit_loss(locations: Sequence[Any], start: date, end: date) -> ProfitLoss:
    if end < start:
        raise errors.ValidationError(fields={"end": ["The end is before the start."]})
    sums, accts, currency = _totals(locations, start=start, through=end)
    revenue = _rows(sums, accts, lambda a: a.type == AccountType.REVENUE, credit_normal=True)
    cogs = _rows(sums, accts, lambda a: chart.is_cogs(a.code, a.type), credit_normal=False)
    expenses = _rows(
        sums,
        accts,
        lambda a: a.type == AccountType.EXPENSE and not chart.is_cogs(a.code, a.type),
        credit_normal=False,
    )
    total_revenue = sum(r.amount for r in revenue)
    total_cogs = sum(r.amount for r in cogs)
    total_expenses = sum(r.amount for r in expenses)
    return ProfitLoss(
        start=start,
        end=end,
        currency=currency,
        revenue=revenue,
        total_revenue=total_revenue,
        cogs=cogs,
        total_cogs=total_cogs,
        gross_profit=total_revenue - total_cogs,
        expenses=expenses,
        total_expenses=total_expenses,
        net_income=total_revenue - total_cogs - total_expenses,
    )


@dataclass
class BalanceSheet:
    as_of: date
    currency: str
    assets: list[AmountRow]
    total_assets: int
    liabilities: list[AmountRow]
    total_liabilities: int
    equity: list[AmountRow]
    current_earnings: int  # all revenue minus all expense up to as_of (no year-end close yet)
    total_equity: int
    total_liabilities_and_equity: int
    balanced: bool = field(init=False)

    def __post_init__(self) -> None:
        self.balanced = self.total_assets == self.total_liabilities_and_equity


def balance_sheet(locations: Sequence[Any], as_of: date) -> BalanceSheet:
    sums, accts, currency = _totals(locations, through=as_of)
    assets = _rows(sums, accts, lambda a: a.type == AccountType.ASSET, credit_normal=False)
    liabilities = _rows(sums, accts, lambda a: a.type == AccountType.LIABILITY, credit_normal=True)
    equity = _rows(sums, accts, lambda a: a.type == AccountType.EQUITY, credit_normal=True)
    revenue = sum(
        r.amount
        for r in _rows(sums, accts, lambda a: a.type == AccountType.REVENUE, credit_normal=True)
    )
    expense = sum(
        r.amount
        for r in _rows(sums, accts, lambda a: a.type == AccountType.EXPENSE, credit_normal=False)
    )
    earnings = revenue - expense
    total_assets = sum(r.amount for r in assets)
    total_liabilities = sum(r.amount for r in liabilities)
    total_equity = sum(r.amount for r in equity) + earnings
    return BalanceSheet(
        as_of=as_of,
        currency=currency,
        assets=assets,
        total_assets=total_assets,
        liabilities=liabilities,
        total_liabilities=total_liabilities,
        equity=equity,
        current_earnings=earnings,
        total_equity=total_equity,
        total_liabilities_and_equity=total_liabilities + total_equity,
    )


@dataclass
class LedgerRow:
    entry_id: UUID
    entry_date: date
    reference: str
    source: str
    memo: str
    line_memo: str
    debit: int
    credit: int
    balance: int


@dataclass
class GeneralLedger:
    account: Account
    start: date
    end: date
    currency: str
    opening_balance: int
    closing_balance: int
    total_debit: int
    total_credit: int
    count: int
    page: int
    page_size: int
    rows: list[LedgerRow]


def general_ledger(
    locations: Sequence[Any],
    account: Account,
    start: date,
    end: date,
    *,
    page: int = 1,
    page_size: int = 50,
) -> GeneralLedger:
    """Account detail with a running balance (on the account's normal side). The balance is a
    window sum over the whole period, so any page shows the right running figure."""
    if end < start:
        raise errors.ValidationError(fields={"end": ["The end is before the start."]})
    page_size = max(1, min(page_size, MAX_EXPORT_ROWS))
    page = max(1, page)
    org_id, currency, scope = _scope(locations)
    if account.organization_id != org_id:
        raise errors.NotFound()
    base = JournalLine.objects.filter(scope, account=account)
    opening = base.filter(entry__entry_date__lt=start).aggregate(
        d=Coalesce(Sum("debit"), 0), c=Coalesce(Sum("credit"), 0)
    )
    opening_balance = _normal_balance(account.type, int(opening["d"]), int(opening["c"]))
    in_period = base.filter(entry__entry_date__gte=start, entry__entry_date__lte=end)
    totals = in_period.aggregate(
        d=Coalesce(Sum("debit"), 0), c=Coalesce(Sum("credit"), 0), n=Count("id")
    )
    sign = 1 if account.type in DEBIT_NORMAL else -1
    ordering = ("entry__entry_date", "entry__created_at", "entry_id", "id")
    page_qs = (
        in_period.annotate(
            running=Window(Sum(F("debit") - F("credit")), order_by=[F(o) for o in ordering])
        )
        .select_related("entry")
        .order_by(*ordering)
    )
    offset = (page - 1) * page_size
    rows = [
        LedgerRow(
            entry_id=ln.entry_id,
            entry_date=ln.entry.entry_date,
            reference=ln.entry.reference,
            source=ln.entry.source,
            memo=ln.entry.memo,
            line_memo=ln.memo,
            debit=int(ln.debit),
            credit=int(ln.credit),
            balance=opening_balance + sign * int(ln.running),
        )
        for ln in page_qs[offset : offset + page_size]
    ]
    period_debit, period_credit = int(totals["d"]), int(totals["c"])
    return GeneralLedger(
        account=account,
        start=start,
        end=end,
        currency=currency,
        opening_balance=opening_balance,
        closing_balance=opening_balance + sign * (period_debit - period_credit),
        total_debit=period_debit,
        total_credit=period_credit,
        count=int(totals["n"]),
        page=page,
        page_size=page_size,
        rows=rows,
    )
