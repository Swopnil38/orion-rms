"""P&L lite (FIN-05) and the multi-location overview (R2).

Finance sits above reporting and intelligence in the layering, so it can combine their
selectors: revenue and COGS from FIN-04, labor from staff, alerts from intelligence.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.db.models import QuerySet
from django.utils import timezone

from apps.core import errors
from apps.core.lookups import get_or_404
from apps.core.money import round_half_up
from apps.core.time import business_day
from apps.intelligence import selectors as intelligence
from apps.reporting import selectors as reporting
from apps.staff import selectors as staff

from .models import ExpenseCategory, OperatingExpense

ALERTS_VIEW = "alerts.view"


# --- Operating expenses --------------------------------------------------------------------------


def expenses(
    location: Any, *, start: date | None = None, end: date | None = None
) -> QuerySet[OperatingExpense]:
    """Live (not voided) expenses at ``location`` whose period overlaps [start, end]."""
    qs = OperatingExpense.objects.filter(
        organization_id=location.organization_id, location=location, voided_at__isnull=True
    )
    if start is not None:
        qs = qs.filter(period_end__gte=start)
    if end is not None:
        qs = qs.filter(period_start__lte=end)
    return qs.select_related("created_by").order_by("-period_start", "category", "created_at")


def get_expense(location: Any, expense_id: UUID | str) -> OperatingExpense:
    return get_or_404(
        OperatingExpense.objects.filter(
            organization_id=location.organization_id, location=location
        ).select_related("created_by"),
        expense_id,
    )


def prorate(amount: int, period_start: date, period_end: date, start: date, end: date) -> int:
    """The part of ``amount`` (spread evenly per day over [period_start, period_end]) that falls
    in [start, end].

    Rounds the running total, not each piece, so adjacent periods always add up to the full
    amount (1000 over 30 days split in three tens → 333 + 334 + 333).
    """
    lo, hi = max(start, period_start), min(end, period_end)
    if hi < lo:
        return 0
    days = (period_end - period_start).days + 1

    def through(n: int) -> int:
        return round_half_up(Decimal(amount) * n / days)

    return through((hi - period_start).days + 1) - through((lo - period_start).days)


def expenses_by_category(location: Any, start: date, end: date) -> dict[str, int]:
    totals: dict[str, int] = defaultdict(int)
    for e in expenses(location, start=start, end=end):
        totals[e.category] += prorate(int(e.amount), e.period_start, e.period_end, start, end)
    return dict(totals)


# --- P&L -----------------------------------------------------------------------------------------


@dataclass
class ExpenseLine:
    category: str
    label: str
    amount: int


@dataclass
class PnL:
    """A simple P&L for [start, end] (business days, inclusive)."""

    name: str
    currency: str
    start: date
    end: date
    revenue: int
    cogs: int
    labor: int
    expenses: list[ExpenseLine]
    location_id: UUID | None = None

    @property
    def operating_expenses(self) -> int:
        return sum(e.amount for e in self.expenses)

    @property
    def gross_profit(self) -> int:
        return self.revenue - self.cogs

    @property
    def prime_cost(self) -> int:
        return self.cogs + self.labor

    @property
    def net_operating_income(self) -> int:
        return self.revenue - self.prime_cost - self.operating_expenses

    @property
    def cogs_percent_bp(self) -> int | None:
        return reporting.percent_bp(self.cogs, self.revenue)

    @property
    def labor_percent_bp(self) -> int | None:
        return reporting.percent_bp(self.labor, self.revenue)

    @property
    def prime_cost_percent_bp(self) -> int | None:
        return reporting.percent_bp(self.prime_cost, self.revenue)

    @property
    def operating_expenses_percent_bp(self) -> int | None:
        return reporting.percent_bp(self.operating_expenses, self.revenue)

    @property
    def net_operating_income_percent_bp(self) -> int | None:
        return reporting.percent_bp(self.net_operating_income, self.revenue)


def _expense_lines(totals: dict[str, int]) -> list[ExpenseLine]:
    return [
        ExpenseLine(category=c.value, label=str(c.label), amount=totals[c.value])
        for c in ExpenseCategory
        if totals.get(c.value)
    ]


def pnl(location: Any, start: date, end: date) -> PnL:
    """Revenue (net sales), COGS (actual food cost, FIN-04), labor (wages for worked time, as
    in the EOD report) and operating expenses prorated to the period."""
    food = reporting.food_cost(location, start, end)
    return PnL(
        name=location.name,
        currency=location.currency,
        start=start,
        end=end,
        revenue=food.net_sales,
        cogs=food.actual_cost,
        labor=staff.labor_cost(location, start, end + timedelta(days=1)),
        expenses=_expense_lines(expenses_by_category(location, start, end)),
        location_id=location.id,
    )


@dataclass
class OrgPnL:
    organization_id: UUID
    total: PnL
    locations: list[PnL] = field(default_factory=list)


def org_pnl(organization: Any, locations: Iterable[Any], start: date, end: date) -> OrgPnL:
    """Each location's P&L and their sum. All locations must share one currency."""
    rows = [pnl(loc, start, end) for loc in sorted(locations, key=lambda loc: loc.name)]
    currencies = {r.currency for r in rows}
    if len(currencies) > 1:
        raise errors.BusinessRuleViolation(
            "These locations use different currencies; compare them one at a time.",
            code="mixed_currencies",
        )
    expense_totals: dict[str, int] = defaultdict(int)
    for r in rows:
        for e in r.expenses:
            expense_totals[e.category] += e.amount
    total = PnL(
        name=organization.name,
        currency=next(iter(currencies), "USD"),
        start=start,
        end=end,
        revenue=sum(r.revenue for r in rows),
        cogs=sum(r.cogs for r in rows),
        labor=sum(r.labor for r in rows),
        expenses=_expense_lines(expense_totals),
    )
    return OrgPnL(organization_id=organization.id, total=total, locations=rows)


# --- Multi-location overview (R2) ----------------------------------------------------------------


@dataclass
class LocationOverview:
    location_id: UUID
    location_name: str
    organization_id: UUID
    organization_name: str
    currency: str
    business_day: date
    net_sales: int
    open_sales: int
    checks: int
    covers: int
    open_checks: int
    labor_cost: int
    labor_percent_bp: int | None
    open_alerts: int | None  # None when the viewer cannot see the alerts feed there


def location_overview(
    location: Any, permissions: Iterable[str], *, now: datetime | None = None
) -> LocationOverview:
    """Today so far at one location, with the open alerts this viewer may see there."""
    now = now or timezone.now()
    perms = frozenset(permissions)
    snap = reporting.today_snapshot(location, now=now)
    alerts = intelligence.feed(location, perms).count() if ALERTS_VIEW in perms else None
    return LocationOverview(
        location_id=location.id,
        location_name=location.name,
        organization_id=location.organization_id,
        organization_name=location.organization.name,
        currency=location.currency,
        business_day=business_day(location, now),
        net_sales=snap.net_sales,
        open_sales=snap.open_sales,
        checks=snap.checks,
        covers=snap.covers,
        open_checks=snap.open_checks,
        labor_cost=snap.labor_cost,
        labor_percent_bp=snap.labor_percent_bp,
        open_alerts=alerts,
    )


def overview(
    accesses: Iterable[tuple[Any, Iterable[str]]], *, now: datetime | None = None
) -> list[LocationOverview]:
    """One row per (location, the viewer's permissions there), sorted by name."""
    now = now or timezone.now()
    rows = [location_overview(loc, perms, now=now) for loc, perms in accesses]
    return sorted(rows, key=lambda r: (r.organization_name, r.location_name))
