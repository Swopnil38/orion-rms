"""INV-08: suggested purchase orders from forecast usage (AI-ATLAS, PRD §5.10).

For each supplier, for each ingredient whose preferred supplier it is and that is stocked here:

    need = forecast usage over the supplier's lead time + par level − on hand − already on order

where forecast usage is forecast portions × recipe usage per portion, with prep items replaced by
their raw ingredients for the part not already prepped. "Already on order" counts draft, sent and
part-received POs, so approving a suggestion and re-running does not suggest it again. Positive
needs are rounded up to whole purchase units (the supplier's own unit when there is one) and
priced at the last cost paid. One recommendation per supplier per day; approving it creates a
draft PO (``atlas.purchase_order`` executor) the buyer can still edit and send.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from apps.accounts import permissions as perms
from apps.core.money import round_half_up
from apps.core.time import business_day_bounds
from apps.inventory import selectors as inventory

from .. import selectors, services
from .forecast import MODEL_VERSION as FORECAST_VERSION

MODEL_VERSION = "atlas-po-v1"
MAX_PREP_DEPTH = 3
ZERO = Decimal(0)


def _money(cents: int) -> str:
    return f"${Decimal(cents) / 100:,.2f}"


def _q(value: Decimal) -> str:
    return f"{value.quantize(Decimal(1)) if abs(value) >= 10 else value.quantize(Decimal('0.1'))}"


def forecast_usage(
    location: Any, days: list[date], on_hand: dict[UUID, Decimal]
) -> dict[UUID, Decimal]:
    """Ingredient id → base units the item forecast uses over ``days``, prep exploded."""
    org = location.organization
    portions: dict[UUID, Decimal] = defaultdict(Decimal)
    for r in selectors.forecast_rows(
        location, subject="item", days=days, model_version=FORECAST_VERSION
    ).filter(hour__isnull=True):
        if r.subject_id is not None:
            portions[r.subject_id] += r.value
    usage: dict[UUID, Decimal] = defaultdict(Decimal)
    for item_id, per_portion in inventory.item_recipe_usage(org, portions).items():
        for ing_id, qty in per_portion.items():
            usage[ing_id] += qty * portions[item_id]
    preps = inventory.prep_recipes(org)
    for _ in range(MAX_PREP_DEPTH):
        exploded = False
        for prep_id in [i for i in list(usage) if i in preps]:
            net = usage.pop(prep_id) - max(on_hand.get(prep_id, ZERO), ZERO)
            recipe = preps[prep_id]
            if net <= 0 or recipe.yield_quantity <= 0:
                continue
            for ing_id, per_batch in recipe.lines:
                usage[ing_id] += per_batch * net / recipe.yield_quantity
                exploded = True
        if not exploded:
            break
    return dict(usage)


def _unit_for(ingredient: Any, supplier_id: UUID) -> Any:
    units = list(ingredient.purchase_units.all())
    return next((u for u in units if u.supplier_id == supplier_id), None) or next(
        (u for u in units if u.supplier_id is None), None
    )


def generate_purchase_suggestions(location: Any, as_of: date) -> int:
    """One ``atlas.purchase_order`` recommendation per supplier with something to order."""
    rows = [r for r in inventory.stock_rows(location) if r.stock is not None]
    on_hand = {r.ingredient.id: r.on_hand for r in rows}
    on_order = inventory.open_order_quantities(location)
    by_supplier: dict[UUID, list[Any]] = defaultdict(list)
    for r in rows:
        supplier = r.ingredient.preferred_supplier
        if supplier is not None and supplier.archived_at is None and not r.ingredient.is_prep:
            by_supplier[supplier.id].append(r)
    expires = business_day_bounds(location, as_of)[1]
    usage_cache: dict[int, dict[UUID, Decimal]] = {}
    made = 0
    for supplier_id, ingredient_rows in by_supplier.items():
        supplier = ingredient_rows[0].ingredient.preferred_supplier
        lead = max(int(supplier.lead_time_days), 1)
        if lead not in usage_cache:
            days = [as_of + timedelta(days=i) for i in range(lead)]
            usage_cache[lead] = forecast_usage(location, days, on_hand)
        usage = usage_cache[lead]
        lines, evidence = [], {}
        for r in sorted(ingredient_rows, key=lambda r: r.ingredient.name):
            ing = r.ingredient
            use = usage.get(ing.id, ZERO)
            par = r.stock.par_level
            have = max(r.on_hand, ZERO)
            coming = on_order.get(ing.id, ZERO)
            need = use + par - have - coming
            if need <= 0:
                continue
            unit = _unit_for(ing, supplier_id)
            per = unit.base_quantity if unit else Decimal(1)
            quantity = Decimal(math.ceil(need / per))
            cost = r.stock.last_unit_cost or r.stock.avg_unit_cost
            unit_price = round_half_up(cost * per)
            unit_name = unit.name if unit else ing.base_unit
            lines.append(
                {
                    "ingredient_id": str(ing.id),
                    "ingredient_name": ing.name,
                    "purchase_unit_id": str(unit.id) if unit else None,
                    "unit_name": unit_name,
                    "quantity": str(quantity),
                    "unit_price": unit_price,
                    "why": (
                        f"{ing.name}: use {_q(use)} + par {_q(par)} − on hand {_q(have)} − "
                        f"on order {_q(coming)} = {_q(need)} {ing.base_unit} → "
                        f"{quantity} × {unit_name}"
                    ),
                }
            )
            evidence[str(ing.id)] = {
                "usage": str(use.quantize(Decimal("0.01"))),
                "par": str(par),
                "on_hand": str(have),
                "on_order": str(coming),
                "need": str(need.quantize(Decimal("0.01"))),
            }
        if not lines:
            continue
        total = sum(round_half_up(Decimal(ln["quantity"]) * ln["unit_price"]) for ln in lines)
        minimum = int(supplier.minimum_order)
        notes = [ln["why"] for ln in lines[:8]]
        if len(lines) > 8:
            notes.append(f"…and {len(lines) - 8} more.")
        if minimum and total < minimum:
            notes.append(f"Below {supplier.name}'s {_money(minimum)} minimum order.")
        made += bool(
            services.recommend(
                location=location,
                domain="atlas",
                kind="atlas.purchase_order",
                severity="info",
                title=f"Order {len(lines)} items from {supplier.name} (about {_money(total)})",
                explanation=(
                    f"Forecast usage over the {lead}-day lead time plus par, minus what is on "
                    f"hand and already on order:\n" + "\n".join(notes)
                ),
                evidence={
                    "supplier_id": str(supplier_id),
                    "lead_time_days": lead,
                    "forecast_model": FORECAST_VERSION,
                    "lines": evidence,
                },
                payload={"supplier_id": str(supplier_id), "lines": lines},
                view_permission=perms.INVENTORY_PURCHASE,
                model_version=MODEL_VERSION,
                dedupe_key=f"atlas:po:{supplier_id}:{as_of.isoformat()}",
                expires_at=expires,
                source="model",
            )
        )
    return made
