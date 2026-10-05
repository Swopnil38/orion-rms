"""AI-SAGE v1: the menu engineering matrix, price-change suggestions and margin-erosion alerts
(MNU-06, PRD §5.10).

Every item is placed on the classic popularity-vs-margin matrix from the last 28 days of closed
checks and today's theoretical plate cost. Price suggestions are bounded by an explicit rule and
carry their projected impact; nothing changes until a person approves it.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from apps.accounts import permissions as perms
from apps.core.money import round_half_up
from apps.inventory import selectors as inventory
from apps.menu import selectors as menu
from apps.orders import selectors as orders

from .. import services

MODEL_VERSION = "sage-rules-v1"
PERIOD_DAYS = 28
MIN_TOTAL_UNITS = 50  # fewer sales than this and the matrix would be noise
POPULARITY_FACTOR_BP = 7000  # popular = at least 70% of an even share of units
TARGET_FOOD_COST_BP = 3000  # price suggestions aim for plate cost at 30% of price
MAX_RISE_BP = 800  # never suggest more than +8% in one step
MIN_RISE_BP = 200  # a rise under 2% is not worth a menu change
PRICE_STEP = 25  # prices land on a quarter
ELASTICITY_BP = 10_000  # cautious case: volume falls 1% per 1% of price rise
MIN_COST_RISE_BP = 800  # ingredient cost must rise 8% ...
MIN_PLATE_DELTA = 10  # ... and move a plate by at least 10 cents
RECENT_DAYS = 14
BASELINE_DAYS = 90

STAR, PLOWHORSE, PUZZLE, DOG = "star", "plowhorse", "puzzle", "dog"
QUADRANT_HINT = {
    STAR: "Popular and profitable. Protect it: keep it visible and the recipe consistent.",
    PLOWHORSE: "Popular but thin margin. A small price rise or a cheaper plate lifts profit.",
    PUZZLE: "Profitable but under-ordered. Try a better description or position.",
    DOG: "Neither popular nor profitable. Rework it or drop it.",
}


def _money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    return f"{sign}${Decimal(abs(cents)) / 100:,.2f}"


def _pct(bp: int) -> str:
    return f"{Decimal(bp) / 100:.1f}%"


@dataclass
class MatrixRow:
    item_id: UUID
    name: str
    category: str
    units: int
    price: int
    plate_cost: int
    margin: int  # contribution per unit, cents
    margin_total: int  # margin x units over the period
    food_cost_bp: int
    mix_bp: int  # share of all classified units
    quadrant: str
    hint: str


@dataclass
class Matrix:
    period_start: date
    period_end: date  # exclusive
    total_units: int
    popularity_threshold_bp: int
    margin_threshold: int  # weighted average contribution per unit, cents
    rows: list[MatrixRow]
    unclassified: list[dict[str, Any]]
    message: str


def _units_sold(location: Any, start: date, end: date) -> dict[UUID, int]:
    sold: dict[UUID, int] = defaultdict(int)
    for item_id, qty in (
        orders.items_between(location, start, end)
        .filter(check_ref__status="closed")
        .exclude(status="voided")
        .values_list("item_id", "quantity")
    ):
        sold[item_id] += qty
    return sold


def build_matrix(location: Any, as_of: date) -> Matrix:
    start = as_of - timedelta(days=PERIOD_DAYS)
    org = location.organization
    sold = _units_sold(location, start, as_of)
    costs = inventory.plate_costs_for_items(location)
    settings = menu.item_settings_for_location(location)
    items = [i for i in menu.items(org) if i.is_active]
    names = menu.category_names(org, [i.id for i in items])
    rows: list[MatrixRow] = []
    unclassified: list[dict[str, Any]] = []
    for item in items:
        price = menu.effective_price(item, settings.get(item.id))
        cost = costs.get(item.id)
        if cost is None or price <= 0:
            unclassified.append({"item_id": item.id, "name": item.name, "reason": "no_recipe"})
            continue
        units = sold.get(item.id, 0)
        rows.append(
            MatrixRow(
                item_id=item.id,
                name=item.name,
                category=names.get(item.id, ""),
                units=units,
                price=price,
                plate_cost=cost,
                margin=price - cost,
                margin_total=(price - cost) * units,
                food_cost_bp=cost * 10_000 // price,
                mix_bp=0,
                quadrant=DOG,
                hint="",
            )
        )
    total = sum(r.units for r in rows)
    matrix = Matrix(start, as_of, total, 0, 0, rows, unclassified, "")
    if not rows or total < MIN_TOTAL_UNITS:
        matrix.message = (
            f"Not enough sales yet: {total} units of costed items in the last {PERIOD_DAYS} days "
            f"(need {MIN_TOTAL_UNITS}). Add recipes and keep trading."
        )
        for r in rows:
            r.quadrant, r.hint = "", "Not enough sales to classify yet."
        return matrix
    pop_threshold = POPULARITY_FACTOR_BP // len(rows)
    margin_threshold = round_half_up(Decimal(sum(r.margin_total for r in rows)) / total)
    for r in rows:
        r.mix_bp = r.units * 10_000 // total
        popular = r.mix_bp >= pop_threshold
        profitable = r.margin >= margin_threshold
        if popular:
            r.quadrant = STAR if profitable else PLOWHORSE
        else:
            r.quadrant = PUZZLE if profitable else DOG
        r.hint = QUADRANT_HINT[r.quadrant]
    rows.sort(key=lambda r: (-r.margin_total, r.name))
    matrix.popularity_threshold_bp = pop_threshold
    matrix.margin_threshold = margin_threshold
    return matrix


# --- Price-change suggestions ------------------------------------------------------------------


def price_bounds(current: int) -> tuple[int, int]:
    """The only prices a suggestion (or an approver's edit) may take: above today's price and at
    most MAX_RISE_BP higher."""
    return current + 1, current + current * MAX_RISE_BP // 10_000


def suggest_price(price: int, cost: int) -> int | None:
    """Raise toward the target food-cost %, capped at MAX_RISE_BP and rounded to a quarter;
    None when the rise would be under MIN_RISE_BP or the item is already on target."""
    if price <= 0 or cost * 10_000 <= price * TARGET_FOOD_COST_BP:
        return None
    needed = -(-cost * 10_000 // TARGET_FOOD_COST_BP)
    cap = price + price * MAX_RISE_BP // 10_000
    target = min(needed, cap)
    new = -(-target // PRICE_STEP) * PRICE_STEP
    if new > cap:
        new = cap // PRICE_STEP * PRICE_STEP
    if (new - price) * 10_000 < price * MIN_RISE_BP:
        return None
    return new


def price_projection(units: int, price: int, new_price: int, cost: int) -> dict[str, int]:
    """Margin change over one period at unchanged volume, and if volume falls with price."""
    old_total = (price - cost) * units
    flat = (new_price - cost) * units - old_total
    rise_bp = (new_price - price) * 10_000 // price
    lost_units = round_half_up(Decimal(units * rise_bp * ELASTICITY_BP) / Decimal(10_000 * 10_000))
    cautious = (new_price - cost) * (units - lost_units) - old_total
    return {
        "units": units,
        "rise_bp": rise_bp,
        "margin_change_flat": flat,
        "lost_units_cautious": lost_units,
        "margin_change_cautious": cautious,
    }


def price_suggestions(location: Any, as_of: date, matrix: Matrix | None = None) -> int:
    matrix = matrix or build_matrix(location, as_of)
    month = as_of.strftime("%Y-%m")
    keep: set[str] = set()
    made = 0
    for r in matrix.rows:
        if r.quadrant != PLOWHORSE:
            continue
        new = suggest_price(r.price, r.plate_cost)
        if new is None:
            continue
        proj = price_projection(r.units, r.price, new, r.plate_cost)
        key = f"sage:price:{r.item_id}:{month}"
        keep.add(key)
        rec = services.recommend(
            location=location,
            domain="sage",
            kind="sage.price_change",
            severity="info",
            title=f"Raise {r.name} from {_money(r.price)} to {_money(new)}",
            explanation=(
                f"{r.name} is a plowhorse: {r.units} sold in {PERIOD_DAYS} days "
                f"({_pct(r.mix_bp)} of costed sales; popular from "
                f"{_pct(matrix.popularity_threshold_bp)}) but it earns {_money(r.margin)} a plate "
                f"against a menu average of {_money(matrix.margin_threshold)}. Plate cost "
                f"{_money(r.plate_cost)} is {_pct(r.food_cost_bp)} of the price; the target is "
                f"{_pct(TARGET_FOOD_COST_BP)}. Rule: raise toward the target, at most "
                f"{_pct(MAX_RISE_BP)} in one step, rounded to {_money(PRICE_STEP)}. At "
                f"{_money(new)} (+{_pct(proj['rise_bp'])}) food cost drops to "
                f"{_pct(r.plate_cost * 10_000 // new)} and margin changes by "
                f"{_money(proj['margin_change_flat'])} per {PERIOD_DAYS} days if volume holds, or "
                f"{_money(proj['margin_change_cautious'])} if {proj['lost_units_cautious']} "
                f"plates are lost in step with the price."
            ),
            evidence={
                "item_id": str(r.item_id),
                "period": [matrix.period_start.isoformat(), matrix.period_end.isoformat()],
                "quadrant": r.quadrant,
                "units": r.units,
                "mix_bp": r.mix_bp,
                "price": r.price,
                "plate_cost": r.plate_cost,
                "food_cost_bp": r.food_cost_bp,
                "margin": r.margin,
                "menu_margin_threshold": matrix.margin_threshold,
                "target_food_cost_bp": TARGET_FOOD_COST_BP,
                "max_rise_bp": MAX_RISE_BP,
                "projection": proj,
                "rule": (
                    f"plowhorse; raise toward {TARGET_FOOD_COST_BP}bp food cost, "
                    f"<= +{MAX_RISE_BP}bp, step {PRICE_STEP}c"
                ),
            },
            payload={"item_id": str(r.item_id), "current_price": r.price, "new_price": new},
            view_permission=perms.MENU_PRICE_APPROVE,
            model_version=MODEL_VERSION,
            dedupe_key=key,
        )
        made += rec is not None
    services.expire_resolved(location=location, kind="sage.price_change", keep=keep)
    return made


# --- Margin erosion ----------------------------------------------------------------------------

Bucket = tuple[Decimal, Decimal]  # (received quantity, received value)


def margin_erosion_alerts(location: Any, as_of: date) -> int:
    """Alert when what we pay for an ingredient has drifted up against the last quarter."""
    tz = ZoneInfo(location.timezone)

    def at(day: date) -> datetime:
        return datetime.combine(day, time(0, 0), tz)

    recent_from = at(as_of - timedelta(days=RECENT_DAYS))
    base_from = at(as_of - timedelta(days=BASELINE_DAYS))
    until = at(as_of + timedelta(days=1))
    recent: dict[UUID, Bucket] = {}
    base: dict[UUID, Bucket] = {}
    labels: dict[UUID, tuple[str, str]] = {}
    for m in inventory.movements_between(location, ["receive"], base_from, until):
        if m.quantity <= 0 or m.unit_cost <= 0:
            continue
        bucket = recent if m.created_at >= recent_from else base
        qty, value = bucket.get(m.ingredient_id, (Decimal(0), Decimal(0)))
        bucket[m.ingredient_id] = (qty + m.quantity, value + m.quantity * m.unit_cost)
        labels[m.ingredient_id] = (m.ingredient.name, m.ingredient.base_unit)
    drifted: dict[UUID, tuple[Decimal, Decimal, int]] = {}
    for ing_id, (rq, rv) in recent.items():
        if ing_id not in base:
            continue
        was, now = base[ing_id][1] / base[ing_id][0], rv / rq
        rise_bp = int((now - was) * 10_000 / was)
        if rise_bp >= MIN_COST_RISE_BP:
            drifted[ing_id] = (was, now, rise_bp)
    if not drifted:
        return 0
    org = location.organization
    settings = menu.item_settings_for_location(location)
    items = {i.id: i for i in menu.items(org) if i.is_active}
    usage = inventory.item_recipe_usage(org, items.keys())
    week = as_of.isocalendar()[:2]
    made = 0
    for ing_id, (was, now, rise_bp) in drifted.items():
        name, unit = labels[ing_id]
        affected: list[dict[str, Any]] = []
        for item_id, used in usage.items():
            per_plate = used.get(ing_id)
            if per_plate is None or item_id not in items:
                continue
            delta = round_half_up(per_plate * (now - was))
            price = menu.effective_price(items[item_id], settings.get(item_id))
            if delta >= MIN_PLATE_DELTA and price > 0:
                affected.append(
                    {
                        "item_id": str(item_id),
                        "name": items[item_id].name,
                        "plate_cost_increase": delta,
                        "price": price,
                        "margin_loss_bp": delta * 10_000 // price,
                    }
                )
        if not affected:
            continue
        affected.sort(key=lambda a: -int(a["plate_cost_increase"]))
        listing = "; ".join(
            f"{a['name']} +{_money(a['plate_cost_increase'])} a plate "
            f"({_pct(a['margin_loss_bp'])} of its price)"
            for a in affected[:5]
        )
        rec = services.recommend(
            location=location,
            domain="sage",
            kind="sage.margin_erosion",
            severity="warning",
            title=f"{name} cost is up {_pct(rise_bp)}: {len(affected)} dishes lose margin",
            explanation=(
                f"We paid {_money(round_half_up(now * 1000))} per 1,000 {unit} for {name} in the "
                f"last {RECENT_DAYS} days against {_money(round_half_up(was * 1000))} over the "
                f"{BASELINE_DAYS - RECENT_DAYS} days before (+{_pct(rise_bp)}). Effect on "
                f"plates: {listing}. Consider a supplier quote, a price change or a portion "
                f"review."
            ),
            evidence={
                "ingredient_id": str(ing_id),
                "recent_unit_cost": str(now),
                "baseline_unit_cost": str(was),
                "rise_bp": rise_bp,
                "affected": affected,
                "rule": (
                    f"received cost >= +{MIN_COST_RISE_BP}bp vs the prior "
                    f"{BASELINE_DAYS - RECENT_DAYS} days and >= {MIN_PLATE_DELTA}c per plate"
                ),
            },
            view_permission=perms.REPORTS_FOOD_COST,
            model_version=MODEL_VERSION,
            dedupe_key=f"sage:erosion:{ing_id}:{week[0]}-{week[1]}",
        )
        made += rec is not None
    return made


def generate(location: Any, as_of: date) -> int:
    matrix = build_matrix(location, as_of)
    return price_suggestions(location, as_of, matrix) + margin_erosion_alerts(location, as_of)
