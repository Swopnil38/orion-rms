"""Reports computed from other domains' selectors (FIN-01..03, STF-06 tips and payroll).

Read-only: nothing here writes. Sales follow one rule everywhere:
net = total - service charge - tax (works for tax-inclusive and exclusive pricing),
gross = net + discounts and comps. Only closed checks count as sales.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.db.models import Sum
from django.utils import timezone

from apps.accounts import selectors as accounts
from apps.core.money import round_half_up
from apps.core.time import business_day, business_day_bounds
from apps.inventory import selectors as inventory
from apps.kitchen import selectors as kitchen
from apps.menu import selectors as menu
from apps.orders import selectors as orders
from apps.orders.pricing import allocate
from apps.payments import selectors as payments
from apps.staff import selectors as staff

UNCATEGORIZED = "Uncategorized"


@dataclass
class SalesRow:
    key: str
    label: str
    quantity: int = 0
    checks: int = 0
    covers: int = 0
    gross: int = 0
    discounts: int = 0
    net: int = 0
    tax: int = 0
    tips: int = 0


@dataclass
class TenderRow:
    tender: str
    count: int = 0
    amount: int = 0
    tips: int = 0
    refunds: int = 0


@dataclass
class VoidRow:
    check_number: int
    name: str
    quantity: int
    amount: int
    reason: str
    was_made: bool | None
    server: str


@dataclass
class DrawerRow:
    drawer: str
    opened_by: str
    counted: int | None
    expected: int | None
    over_short: int | None


@dataclass
class Totals:
    gross: int = 0
    discounts: int = 0
    comps: int = 0
    net: int = 0
    service_charges: int = 0
    tax: int = 0
    tips: int = 0
    checks: int = 0
    covers: int = 0

    @property
    def average_check(self) -> int:
        return self.net // self.checks if self.checks else 0

    @property
    def average_cover(self) -> int:
        return self.net // self.covers if self.covers else 0


@dataclass
class EndOfDay:
    location_name: str
    currency: str
    business_day: date
    totals: Totals
    by_category: list[SalesRow]
    by_item: list[SalesRow]
    by_server: list[SalesRow]
    by_channel: list[SalesRow]
    by_tender: list[TenderRow]
    voids: list[VoidRow]
    voided_checks: int
    voided_checks_amount: int
    comps: list[SalesRow]
    open_checks: int
    labor_minutes: int
    labor_cost: int
    labor_percent_bp: int | None
    drawers: list[DrawerRow]
    over_short_total: int


def _net(total: int, service_charge: int, tax: int) -> int:
    return int(total) - int(service_charge) - int(tax)


def _sorted(rows: dict[Any, SalesRow]) -> list[SalesRow]:
    return sorted(rows.values(), key=lambda r: (-r.net, r.label))


def end_of_day(location: Any, day: date) -> EndOfDay:
    """End-of-day report for one business day (FIN-01)."""
    all_checks = list(orders.checks_between(location, day, day + timedelta(days=1)))
    closed = [c for c in all_checks if c.status == "closed"]
    voided = [c for c in all_checks if c.status == "voided"]
    closed_ids = [c.id for c in closed]
    items = [
        i
        for i in orders.items_between(location, day, day + timedelta(days=1))
        if i.check_ref.status in ("closed", "voided")
    ]
    categories = menu.category_names(location.organization, {i.item_id for i in items})

    totals = Totals()
    by_server: dict[Any, SalesRow] = {}
    by_channel: dict[Any, SalesRow] = {}
    comps_by_reason: dict[str, SalesRow] = {}
    for c in closed:
        net = _net(c.total, c.service_charge_total, c.tax_total)
        totals.net += net
        totals.discounts += int(c.discount_total)
        totals.service_charges += int(c.service_charge_total)
        totals.tax += int(c.tax_total)
        totals.checks += 1
        totals.covers += c.covers
        for a in c.discounts.all():
            if a.is_comp:
                totals.comps += int(a.amount)
                row = comps_by_reason.setdefault(
                    a.reason or a.name, SalesRow(key=a.reason or a.name, label=a.reason or a.name)
                )
                row.quantity += 1
                row.discounts += int(a.amount)
        check_targets: list[tuple[dict[Any, SalesRow], Any, str]] = [
            (by_server, c.server_id, c.server.full_name),
            (by_channel, c.mode, c.mode),
        ]
        for rows, key, label in check_targets:
            row = rows.setdefault(key, SalesRow(key=str(key), label=label))
            row.checks += 1
            row.covers += c.covers
            row.net += net
            row.discounts += int(c.discount_total)
            row.gross += net + int(c.discount_total)
            row.tax += int(c.tax_total)
    totals.gross = totals.net + totals.discounts

    by_item: dict[Any, SalesRow] = {}
    by_category: dict[Any, SalesRow] = {}
    voids: list[VoidRow] = []
    for i in items:
        if i.status == "voided":
            voids.append(
                VoidRow(
                    check_number=i.check_ref.number,
                    name=i.name,
                    quantity=i.quantity,
                    amount=(int(i.unit_price) + int(i.modifiers_total)) * i.quantity,
                    reason=i.void_reason,
                    was_made=i.void_was_made,
                    server="",
                )
            )
            continue
        if i.check_ref.status != "closed" or i.status == "removed":
            continue
        net = _net(i.line_total, i.line_service_charge, i.line_tax)
        category = categories.get(i.item_id) or UNCATEGORIZED
        item_targets: list[tuple[dict[Any, SalesRow], Any, str]] = [
            (by_item, i.item_id, i.name),
            (by_category, category, category),
        ]
        for rows, key, label in item_targets:
            row = rows.setdefault(key, SalesRow(key=str(key), label=label))
            row.quantity += i.quantity
            row.net += net
            row.discounts += int(i.line_discount)
            row.gross += net + int(i.line_discount)
            row.tax += int(i.line_tax)
    servers = {c.id: c.server.full_name for c in all_checks}
    for v, i in zip(voids, [i for i in items if i.status == "voided"], strict=True):
        v.server = servers.get(i.check_ref_id, "")

    by_tender: dict[str, TenderRow] = {}
    tips_by_check: dict[UUID, int] = defaultdict(int)
    for e in payments.ledger_for_checks(location, closed_ids):
        trow = by_tender.setdefault(e.tender, TenderRow(tender=e.tender))
        if e.kind == "charge":
            trow.count += 1
            trow.amount += int(e.amount)
        else:
            trow.refunds += -int(e.amount)
            trow.amount += int(e.amount)
        trow.tips += int(e.tip)
        tips_by_check[e.check_ref_id] += int(e.tip)
    for c in closed:
        tip = tips_by_check.get(c.id, 0)
        totals.tips += tip
        by_server[c.server_id].tips += tip
        by_channel[c.mode].tips += tip

    minutes = sum(staff.hours_by_user(location, day, day + timedelta(days=1)).values())
    cost = staff.labor_cost(location, day, day + timedelta(days=1))

    drawers = []
    over_short_total = 0
    for s in payments.sessions_for_day(location, day).select_related("drawer", "opened_by"):
        expected = s.expected_cash if s.status == "closed" else payments.expected_cash(s)
        drawers.append(
            DrawerRow(
                drawer=s.drawer.name,
                opened_by=s.opened_by.full_name,
                counted=s.counted_cash,
                expected=expected,
                over_short=s.over_short,
            )
        )
        over_short_total += int(s.over_short or 0)

    return EndOfDay(
        location_name=location.name,
        currency=location.currency,
        business_day=day,
        totals=totals,
        by_category=_sorted(by_category),
        by_item=_sorted(by_item),
        by_server=_sorted(by_server),
        by_channel=_sorted(by_channel),
        by_tender=sorted(by_tender.values(), key=lambda r: -r.amount),
        voids=voids,
        voided_checks=len(voided),
        voided_checks_amount=sum(int(c.total) for c in voided),
        comps=sorted(comps_by_reason.values(), key=lambda r: -r.discounts),
        open_checks=sum(1 for c in all_checks if c.status == "open"),
        labor_minutes=minutes,
        labor_cost=cost,
        labor_percent_bp=cost * 10_000 // totals.net if totals.net > 0 else None,
        drawers=drawers,
        over_short_total=over_short_total,
    )


# --- Server shift report -------------------------------------------------------------------------


@dataclass
class ShiftReport:
    user_id: int
    name: str
    business_day: date
    checks: int
    covers: int
    net: int
    tips: int
    card_tips: int
    cash_collected: int
    open_checks: int

    @property
    def cash_owed(self) -> int:
        """Cash the server holds minus card tips owed to them (positive = they owe the house)."""
        return self.cash_collected - self.card_tips


def shift_report(location: Any, user: Any, day: date) -> ShiftReport:
    """A server's own sales, tips and cash owed for the day (J-01 close)."""
    mine = [
        c
        for c in orders.checks_between(location, day, day + timedelta(days=1))
        if c.server_id == user.pk
    ]
    closed = [c for c in mine if c.status == "closed"]
    tips = card_tips = cash = 0
    for e in payments.ledger_for_checks(location, [c.id for c in closed]):
        tips += int(e.tip)
        if e.tender == "card":
            card_tips += int(e.tip)
        elif e.tender == "cash":
            cash += int(e.amount) + int(e.tip)
    return ShiftReport(
        user_id=user.pk,
        name=user.full_name,
        business_day=day,
        checks=len(closed),
        covers=sum(c.covers for c in closed),
        net=sum(_net(c.total, c.service_charge_total, c.tax_total) for c in closed),
        tips=tips,
        card_tips=card_tips,
        cash_collected=cash,
        open_checks=sum(1 for c in mine if c.status == "open"),
    )


# --- Live dashboard (FIN-02) ---------------------------------------------------------------------


@dataclass
class Snapshot:
    net_sales: int = 0
    open_sales: int = 0
    checks: int = 0
    covers: int = 0
    open_checks: int = 0
    average_ticket_minutes: float | None = None
    labor_cost: int = 0
    labor_percent_bp: int | None = None


@dataclass
class TopItem:
    name: str
    quantity: int
    net: int


@dataclass
class Dashboard:
    business_day: date
    as_of: datetime
    today: Snapshot
    last_week: Snapshot
    top_items: list[TopItem]
    eighty_sixed: list[str] = field(default_factory=list)


def _snapshot(location: Any, day: date, cutoff: datetime) -> Snapshot:
    """The day's figures as they stood at ``cutoff``."""
    snap = Snapshot()
    for c in orders.checks_between(location, day, day + timedelta(days=1)):
        if c.opened_at > cutoff or c.status == "voided":
            continue
        closed_by_cutoff = c.status == "closed" and c.closed_at and c.closed_at <= cutoff
        snap.covers += c.covers
        if closed_by_cutoff:
            snap.checks += 1
            snap.net_sales += _net(c.total, c.service_charge_total, c.tax_total)
        else:
            snap.open_checks += 1
            snap.open_sales += _net(c.total, c.service_charge_total, c.tax_total)
    start, _ = business_day_bounds(location, day)
    minutes = kitchen.ticket_minutes(location, start, cutoff)
    if minutes:
        snap.average_ticket_minutes = round(sum(minutes) / len(minutes), 1)
    snap.labor_cost = staff.labor_cost(location, day, day + timedelta(days=1), now=cutoff)
    sales = snap.net_sales + snap.open_sales
    snap.labor_percent_bp = snap.labor_cost * 10_000 // sales if sales > 0 else None
    return snap


def dashboard(location: Any, *, now: datetime | None = None) -> Dashboard:
    """Today so far vs the same weekday last week up to the same time (FIN-02)."""
    now = now or timezone.now()
    day = business_day(location, now)
    top: dict[UUID, TopItem] = {}
    for i in orders.items_between(location, day, day + timedelta(days=1)):
        if i.status in ("voided", "removed") or i.check_ref.status == "voided":
            continue
        row = top.setdefault(i.item_id, TopItem(name=i.name, quantity=0, net=0))
        row.quantity += i.quantity
        row.net += _net(i.line_total, i.line_service_charge, i.line_tax)
    return Dashboard(
        business_day=day,
        as_of=now,
        today=_snapshot(location, day, now),
        last_week=_snapshot(location, day - timedelta(days=7), now - timedelta(days=7)),
        top_items=sorted(top.values(), key=lambda r: (-r.quantity, r.name))[:5],
        eighty_sixed=[s.item.name for s in menu.eighty_six_list(location)],
    )


# --- Tip pooling and payroll (STF-06) ------------------------------------------------------------


@dataclass
class TipShare:
    user_id: int
    name: str
    role: str
    minutes: int
    points: int
    amount: int


@dataclass
class TipPool:
    method: str
    start: date
    end: date
    pool: int
    shares: list[TipShare]


def tip_pool(location: Any, start: date, end: date) -> TipPool:
    """Split tips earned in [start, end) by the location's rule.

    ``none``: each server keeps the tips on their checks. ``hours``: by minutes worked.
    ``points``: by minutes worked x the points of the role each person mostly worked.
    Shares use the largest remainder so they add up to the pool exactly.
    """
    rules = staff.labor_settings(location)
    method = rules.tip_pool_method
    ledger = list(payments.ledger_between(location, start, end))
    pool = sum(int(e.tip) for e in ledger)
    names = {m.user.pk: m.user.full_name for m in accounts.staff_at_location(location)}
    if method == "none":
        server_of = {
            c.id: c.server_id
            for c in orders.checks(location).filter(id__in={e.check_ref_id for e in ledger})
        }
        by_user: dict[int, int] = defaultdict(int)
        for e in ledger:
            by_user[server_of[e.check_ref_id]] += int(e.tip)
        shares = [
            TipShare(user_id=u, name=names.get(u, ""), role="", minutes=0, points=0, amount=a)
            for u, a in by_user.items()
            if a
        ]
        return TipPool(method, start, end, pool, sorted(shares, key=lambda s: s.name))
    minutes = staff.hours_by_user(location, start, end)
    roles = staff.roles_by_user(location, list(minutes), start, end)
    points_for = rules.tip_pool_role_points or {}
    people = []
    for uid, mins in sorted(minutes.items()):
        role = roles.get(uid, "")
        points = int(points_for.get(role, 0)) if method == "points" else 1
        if mins > 0 and points > 0:
            people.append((uid, role, mins, points))
    weights = [m * p for _, _, m, p in people]
    amounts = allocate(pool, weights) if people and pool > 0 else [0] * len(people)
    shares = [
        TipShare(
            user_id=uid,
            name=names.get(uid, ""),
            role=role,
            minutes=mins,
            points=points if method == "points" else 0,
            amount=amount,
        )
        for (uid, role, mins, points), amount in zip(people, amounts, strict=True)
    ]
    return TipPool(method, start, end, pool, sorted(shares, key=lambda s: s.name))


@dataclass
class PayrollRow:
    user_id: int
    name: str
    email: str
    regular_minutes: int
    overtime_minutes: int
    regular_pay: int
    overtime_pay: int
    tips: int

    @property
    def total(self) -> int:
        return self.regular_pay + self.overtime_pay + self.tips


def payroll(location: Any, week_start: date) -> list[PayrollRow]:
    """Timesheet hours and pay plus pooled tips for one week."""
    sheet = staff.timesheet(location, week_start)
    tips = {
        s.user_id: s.amount
        for s in tip_pool(location, week_start, week_start + timedelta(7)).shares
    }
    emails = {m.user.pk: m.user.email for m in accounts.staff_at_location(location)}
    rows = [
        PayrollRow(
            user_id=r.user_id,
            name=r.name,
            email=emails.get(r.user_id, ""),
            regular_minutes=r.regular_minutes,
            overtime_minutes=r.overtime_minutes,
            regular_pay=r.regular_pay,
            overtime_pay=r.overtime_pay,
            tips=tips.pop(r.user_id, 0),
        )
        for r in sheet
    ]
    for uid, amount in tips.items():  # tips for someone with no closed time this week
        rows.append(PayrollRow(uid, "", emails.get(uid, ""), 0, 0, 0, 0, amount))
    return sorted(rows, key=lambda r: r.name)


# --- Shared period helpers (FIN-04, FIN-05, multi-location) --------------------------------------


def percent_bp(part: int, whole: int) -> int | None:
    """``part`` as basis points of ``whole`` (1% = 100), rounded half-up; None when whole <= 0."""
    if whole <= 0:
        return None
    return round_half_up(Decimal(part) * 10_000 / Decimal(whole))


def net_sales(location: Any, start: date, end: date) -> int:
    """Net sales of checks closed with business days in [start, end) (same rule as FIN-01)."""
    totals = (
        orders.checks_between(location, start, end)
        .filter(status="closed")
        .aggregate(t=Sum("total"), s=Sum("service_charge_total"), x=Sum("tax_total"))
    )
    return int(totals["t"] or 0) - int(totals["s"] or 0) - int(totals["x"] or 0)


def today_snapshot(location: Any, *, now: datetime | None = None) -> Snapshot:
    """Today's figures so far (the "today" half of the FIN-02 dashboard)."""
    now = now or timezone.now()
    return _snapshot(location, business_day(location, now), now)


# --- Trend (Today dashboard charts) --------------------------------------------------------------

TREND_MIN_DAYS = 2
TREND_MAX_DAYS = 90
_ZERO = {"net": 0, "covers": 0, "checks": 0}


@dataclass
class TrendDay:
    business_day: date
    net_sales: int
    covers: int
    checks: int


@dataclass
class TrendHour:
    hour: int
    net_sales: int
    checks: int


@dataclass
class TrendChannel:
    channel: str
    net_sales: int
    checks: int


@dataclass
class Trend:
    business_day: date
    days: list[TrendDay]
    hourly: list[TrendHour]
    sales_by_channel: list[TrendChannel]


def trend(location: Any, *, days: int, now: datetime | None = None) -> Trend:
    """Daily sales for the last ``days`` business days plus today by hour and channel.

    Same rules as the dashboard and end-of-day report: closed checks only, net = total -
    service charge - tax, attributed to the check's business day. Three aggregate queries.
    """
    today = business_day(location, now or timezone.now())
    first = today - timedelta(days=days - 1)
    by_day = orders.closed_sales_by_day(location, first, today + timedelta(days=1))
    daily = []
    for n in range(days):
        d = first + timedelta(days=n)
        row = by_day.get(d, _ZERO)
        daily.append(TrendDay(d, row["net"], row["covers"], row["checks"]))
    by_hour = orders.closed_sales_by_hour(location, today)
    hourly = [
        TrendHour(h, by_hour.get(h, _ZERO)["net"], by_hour.get(h, _ZERO)["checks"])
        for h in range(24)
    ]
    channels = [
        TrendChannel(mode, row["net"], row["checks"])
        for mode, row in orders.closed_sales_by_mode(location, today).items()
    ]
    channels.sort(key=lambda c: (-c.net_sales, c.channel))
    return Trend(business_day=today, days=daily, hourly=hourly, sales_by_channel=channels)


# --- Food cost (FIN-04) --------------------------------------------------------------------------

# Theoretical usage: what recipes say sold items used (sale depletions net of void reversals).
THEORETICAL_KINDS = ("sale", "sale_reversal")
# Actual usage: everything that consumed stock. Receipts, transfers and prep (raw ingredients
# turned into a prep ingredient) move stock without consuming it, so they are excluded.
WASTE_KINDS = ("waste",)
COUNT_KINDS = ("count",)
ACTUAL_KINDS = THEORETICAL_KINDS + WASTE_KINDS + COUNT_KINDS


@dataclass
class FoodCostLine:
    ingredient_id: UUID
    ingredient_name: str
    base_unit: str
    theoretical_quantity: Decimal = Decimal(0)
    actual_quantity: Decimal = Decimal(0)
    waste_quantity: Decimal = Decimal(0)
    count_adjustment_quantity: Decimal = Decimal(0)
    theoretical_cost: int = 0
    actual_cost: int = 0
    waste_cost: int = 0
    count_adjustment_cost: int = 0

    @property
    def variance_quantity(self) -> Decimal:
        return self.actual_quantity - self.theoretical_quantity

    @property
    def variance_cost(self) -> int:
        return self.actual_cost - self.theoretical_cost


@dataclass
class FoodCost:
    start: date
    end: date  # inclusive
    currency: str
    net_sales: int
    theoretical_cost: int
    actual_cost: int
    lines: list[FoodCostLine]

    @property
    def variance_cost(self) -> int:
        return self.actual_cost - self.theoretical_cost

    @property
    def theoretical_percent_bp(self) -> int | None:
        return percent_bp(self.theoretical_cost, self.net_sales)

    @property
    def actual_percent_bp(self) -> int | None:
        return percent_bp(self.actual_cost, self.net_sales)

    @property
    def variance_percent_bp(self) -> int | None:
        return percent_bp(self.variance_cost, self.net_sales)


def period_bounds(location: Any, start: date, end: date) -> tuple[datetime, datetime]:
    """From the start of business day ``start`` to the end of business day ``end``."""
    return business_day_bounds(location, start)[0], business_day_bounds(location, end)[1]


def food_cost(location: Any, start: date, end: date) -> FoodCost:
    """Theoretical vs actual food cost for business days [start, end] (FIN-04).

    Both come from the append-only stock ledger, valued at the unit cost stamped on each
    movement. Usage is positive (the ledger stores consumption as negative quantities):

    - theoretical = recipe depletions for sent items, net of "not made" void reversals;
    - actual = theoretical + waste + count adjustments (shrinkage found by counts).

    With a perpetual ledger this equals opening inventory + purchases - closing inventory,
    leaving out transfers and in-house prep (which move value, not consume it). Variance per
    ingredient = actual - theoretical, in quantity and cost. Percentages are of net sales.
    """
    since, until = period_bounds(location, start, end)
    by_ingredient: dict[UUID, FoodCostLine] = {}
    raw: dict[UUID, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for row in inventory.ledger_totals(location, ACTUAL_KINDS, since, until):
        line = by_ingredient.setdefault(
            row.ingredient_id,
            FoodCostLine(
                ingredient_id=row.ingredient_id,
                ingredient_name=row.ingredient_name,
                base_unit=row.base_unit,
            ),
        )
        bucket = raw[row.ingredient_id]
        if row.kind in THEORETICAL_KINDS:
            line.theoretical_quantity -= row.quantity
            bucket["theoretical"] -= row.value
        elif row.kind in WASTE_KINDS:
            line.waste_quantity -= row.quantity
            bucket["waste"] -= row.value
        else:
            line.count_adjustment_quantity -= row.quantity
            bucket["count"] -= row.value
        line.actual_quantity -= row.quantity
        bucket["actual"] -= row.value
    for ingredient_id, line in by_ingredient.items():
        # One rounding per ingredient; actual is the sum of its rounded parts so every column
        # adds up exactly.
        bucket = raw[ingredient_id]
        line.theoretical_cost = round_half_up(bucket["theoretical"])
        line.waste_cost = round_half_up(bucket["waste"])
        line.count_adjustment_cost = round_half_up(bucket["count"])
        line.actual_cost = line.theoretical_cost + line.waste_cost + line.count_adjustment_cost
    lines = sorted(
        by_ingredient.values(), key=lambda ln: (-abs(ln.variance_cost), ln.ingredient_name)
    )
    return FoodCost(
        start=start,
        end=end,
        currency=location.currency,
        net_sales=net_sales(location, start, end + timedelta(days=1)),
        theoretical_cost=sum(ln.theoretical_cost for ln in lines),
        actual_cost=sum(ln.actual_cost for ln in lines),
        lines=lines,
    )
