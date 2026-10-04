"""AI-VAULT v1: rule-based money-and-loss flags and daily reconciliation (PRD §5.10).

Every flag explains the rule and the numbers. Thresholds are deliberately conservative; they
are module constants so they can move to location settings once owners ask for it.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from apps.accounts import permissions as perms
from apps.core.money import round_half_up
from apps.inventory import selectors as inventory
from apps.orders import selectors as orders
from apps.payments import selectors as payments

from .. import services

MODEL_VERSION = "vault-rules-v1"
BASELINE_DAYS = 28
MIN_SERVER_GROSS = 50_000  # $500 of sales before a server's rates mean anything
MIN_EVENTS = 3
RATE_MULTIPLIER = 2  # flagged when at least twice the location's rate ...
RATE_MIN_GAP_BP = 300  # ... and at least 3 percentage points above it
DRAWER_DAYS = 14
DRAWER_REPEAT_SHORTS = 3
DRAWER_SINGLE_LIMIT = 2_000  # $20 over or short in one count
SHRINK_DAYS = 14
SHRINK_MIN_VALUE = 5_000  # $50 of unexplained loss


def _money(cents: int) -> str:
    return f"${Decimal(cents) / 100:,.2f}"


def _pct(bp: int) -> str:
    return f"{Decimal(bp) / 100:.1f}%"


@dataclass
class ServerRates:
    name: str
    gross: int = 0
    comps: int = 0
    discounts: int = 0
    voids: int = 0
    comp_events: int = 0
    discount_events: int = 0
    void_events: int = 0


def _rate(part: int, whole: int) -> int:
    return part * 10_000 // whole if whole > 0 else 0


def server_rate_flags(location: Any, as_of: date) -> int:
    """Void, comp and discount rates per server vs the location over the last 28 days."""
    start, end = as_of - timedelta(days=BASELINE_DAYS), as_of
    by_server: dict[int, ServerRates] = {}
    for c in orders.checks_between(location, start, end):
        if c.status != "closed":
            continue
        row = by_server.setdefault(
            c.server_id, ServerRates(name=c.server.full_name if c.server else "")
        )
        net = int(c.total) - int(c.tax_total) - int(c.service_charge_total)
        row.gross += net + int(c.discount_total)
        for a in c.discounts.all():
            if a.is_comp:
                row.comps += int(a.amount)
                row.comp_events += 1
            else:
                row.discounts += int(a.amount)
                row.discount_events += 1
    for i in orders.items_between(location, start, end).filter(status="voided"):
        row = by_server.setdefault(i.check_ref.server_id, ServerRates(name=""))
        row.voids += (int(i.unit_price) + int(i.modifiers_total)) * i.quantity
        row.void_events += 1
    total = ServerRates(name="")
    for r in by_server.values():
        total.gross += r.gross
        total.comps += r.comps
        total.discounts += r.discounts
        total.voids += r.voids
    made = 0
    for server_id, r in by_server.items():
        if r.gross < MIN_SERVER_GROSS:
            continue
        for label, part, events, base_part in (
            ("comp", r.comps, r.comp_events, total.comps),
            ("discount", r.discounts, r.discount_events, total.discounts),
            ("void", r.voids, r.void_events, total.voids),
        ):
            mine, base = _rate(part, r.gross), _rate(base_part, total.gross)
            if (
                events < MIN_EVENTS
                or mine < base * RATE_MULTIPLIER
                or mine - base < RATE_MIN_GAP_BP
            ):
                continue
            made += bool(
                services.recommend(
                    location=location,
                    domain="vault",
                    kind=f"vault.{label}_rate",
                    severity="warning",
                    title=f"{r.name}'s {label} rate is {_pct(mine)} vs {_pct(base)} here",
                    explanation=(
                        f"Over the last {BASELINE_DAYS} days {r.name} had {events} {label}s "
                        f"worth {_money(part)} on {_money(r.gross)} of sales ({_pct(mine)}). "
                        f"The location as a whole is at {_pct(base)}. This may be fine "
                        f"(a large party, a training shift); worth a look."
                    ),
                    evidence={
                        "server_id": server_id,
                        "period": [start.isoformat(), end.isoformat()],
                        "server_rate_bp": mine,
                        "location_rate_bp": base,
                        "events": events,
                        "amount": part,
                        "gross": r.gross,
                        "rule": f">= {RATE_MULTIPLIER}x location rate and >= +{RATE_MIN_GAP_BP}bp",
                    },
                    view_permission=perms.REPORTS_VIEW,
                    model_version=MODEL_VERSION,
                    dedupe_key=f"vault:{label}_rate:{server_id}:{as_of.isocalendar()[:2]}",
                )
            )
    return made


def drawer_flags(location: Any, as_of: date) -> int:
    """Repeated shortages by the same person, or one big miss."""
    start = as_of - timedelta(days=DRAWER_DAYS)
    shorts: dict[int, list[Any]] = defaultdict(list)
    made = 0
    for s in payments.closed_sessions_between(location, start, as_of):
        over_short = int(s.over_short or 0)
        if over_short < 0:
            shorts[s.opened_by_id].append(s)
        if abs(over_short) >= DRAWER_SINGLE_LIMIT:
            made += bool(
                services.recommend(
                    location=location,
                    domain="vault",
                    kind="vault.drawer_variance",
                    severity="warning",
                    title=f"{s.drawer.name} was {_money(abs(over_short))} "
                    f"{'short' if over_short < 0 else 'over'} on {s.business_day.isoformat()}",
                    explanation=(
                        f"Counted {_money(int(s.counted_cash or 0))} against "
                        f"{_money(int(s.expected_cash or 0))} expected. Opened by "
                        f"{s.opened_by.full_name}."
                    ),
                    evidence={"session_id": str(s.id), "over_short": over_short},
                    view_permission=perms.PAYMENTS_CASH_VARIANCE,
                    model_version=MODEL_VERSION,
                    dedupe_key=f"vault:drawer:{s.id}",
                )
            )
    for user_id, rows in shorts.items():
        if len(rows) < DRAWER_REPEAT_SHORTS:
            continue
        total = sum(int(r.over_short) for r in rows)
        made += bool(
            services.recommend(
                location=location,
                domain="vault",
                kind="vault.repeat_shortages",
                severity="warning",
                title=f"{rows[0].opened_by.full_name}'s drawers were short {len(rows)} times",
                explanation=(
                    f"In the last {DRAWER_DAYS} days drawers opened by "
                    f"{rows[0].opened_by.full_name} came up short {len(rows)} times, "
                    f"{_money(abs(total))} in total."
                ),
                evidence={
                    "user_id": user_id,
                    "sessions": [str(r.id) for r in rows],
                    "total": total,
                },
                view_permission=perms.PAYMENTS_CASH_VARIANCE,
                model_version=MODEL_VERSION,
                dedupe_key=f"vault:shorts:{user_id}:{as_of.isocalendar()[:2]}",
            )
        )
    return made


def late_refund_flags(location: Any, as_of: date) -> int:
    """Refunds recorded on a later business day than the sale (after that day was closed)."""
    made = 0
    for e in payments.refund_entries_between(location, as_of - timedelta(days=1), as_of):
        if e.business_day <= e.check_ref.business_day:
            continue
        made += bool(
            services.recommend(
                location=location,
                domain="vault",
                kind="vault.refund_after_close",
                severity="info",
                title=f"Refund of {_money(-int(e.amount) - int(e.tip))} on check "
                f"#{e.check_ref.number} after its day closed",
                explanation=(
                    f"Check #{e.check_ref.number} was from {e.check_ref.business_day.isoformat()}; "
                    f"the refund was recorded on {e.business_day.isoformat()}."
                ),
                evidence={"entry_id": str(e.id), "check_id": str(e.check_ref_id)},
                view_permission=perms.REPORTS_VIEW,
                model_version=MODEL_VERSION,
                dedupe_key=f"vault:late_refund:{e.id}",
            )
        )
    return made


def shrinkage_flags(location: Any, as_of: date) -> int:
    """Count adjustments that lost more stock value than the waste log explains."""
    tz = ZoneInfo(location.timezone)
    since = datetime.combine(as_of - timedelta(days=SHRINK_DAYS), time(), tz)
    until = datetime.combine(as_of, time(), tz)
    lost: dict[Any, int] = defaultdict(int)
    wasted: dict[Any, int] = defaultdict(int)
    names: dict[Any, str] = {}
    for m in inventory.movements_between(location, ["count", "waste"], since, until):
        if m.quantity >= 0:
            continue
        value = round_half_up(-m.quantity * m.unit_cost)
        names[m.ingredient_id] = m.ingredient.name
        if m.kind == "count":
            lost[m.ingredient_id] += value
        else:
            wasted[m.ingredient_id] += value
    total_lost = sum(lost.values())
    if total_lost < SHRINK_MIN_VALUE:
        return 0
    top = sorted(lost.items(), key=lambda kv: -kv[1])[:5]
    lines = ", ".join(f"{names[i]} {_money(v)}" for i, v in top)
    return int(
        bool(
            services.recommend(
                location=location,
                domain="vault",
                kind="vault.shrinkage",
                severity="warning",
                title=f"{_money(total_lost)} of stock went missing in counts",
                explanation=(
                    f"Counts in the last {SHRINK_DAYS} days found {_money(total_lost)} less "
                    f"stock than the ledger expected, beyond the {_money(sum(wasted.values()))} "
                    f"logged as waste. Largest: {lines}."
                ),
                evidence={
                    "lost": {str(k): v for k, v in lost.items()},
                    "wasted": {str(k): v for k, v in wasted.items()},
                },
                view_permission=perms.INVENTORY_VIEW,
                model_version=MODEL_VERSION,
                dedupe_key=f"vault:shrink:{as_of.isocalendar()[:2]}",
            )
        )
    )


def reconcile_day(location: Any, day: date) -> int:
    """Payments ledger vs closed checks for one business day (daily reconciliation)."""
    closed = [
        c
        for c in orders.checks_between(location, day, day + timedelta(days=1))
        if c.status == "closed"
    ]
    if not closed:
        return 0
    paid = sum(int(c.paid_total) for c in closed)
    tips = sum(int(c.tip_total) for c in closed)
    entries = list(payments.ledger_for_checks(location, [c.id for c in closed]))
    ledger_paid = sum(int(e.amount) for e in entries)
    ledger_tips = sum(int(e.tip) for e in entries)
    if (paid, tips) == (ledger_paid, ledger_tips):
        return 0
    return int(
        bool(
            services.recommend(
                location=location,
                domain="vault",
                kind="vault.reconciliation",
                severity="critical",
                title=f"Payments don't match checks for {day.isoformat()}",
                explanation=(
                    f"Closed checks show {_money(paid)} paid and {_money(tips)} in tips; the "
                    f"payment ledger shows {_money(ledger_paid)} and {_money(ledger_tips)}. "
                    "Look for a payment recorded outside ORION or a refund not applied."
                ),
                evidence={
                    "day": day.isoformat(),
                    "checks_paid": paid,
                    "checks_tips": tips,
                    "ledger_paid": ledger_paid,
                    "ledger_tips": ledger_tips,
                },
                view_permission=perms.REPORTS_VIEW,
                model_version=MODEL_VERSION,
                dedupe_key=f"vault:reconcile:{day.isoformat()}",
            )
        )
    )


def generate(location: Any, as_of: date) -> int:
    """Run every VAULT rule for the day before ``as_of``. Returns flags raised."""
    return (
        server_rate_flags(location, as_of)
        + drawer_flags(location, as_of)
        + late_refund_flags(location, as_of)
        + shrinkage_flags(location, as_of)
        + reconcile_day(location, as_of - timedelta(days=1))
    )
