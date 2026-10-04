"""ATLAS prep list (KDS-06, R2 half): what to prep today from the item forecast.

For each prep ingredient (an in-house item with its own batch recipe, INV-06) used directly in
menu item recipes: forecast portions × recipe usage = what service will use. Subtract what is
already prepped (on hand); round the shortfall up to whole batches of the prep recipe's yield.
Only the direct use by menu items is counted (a prep item used inside another prep item is not
chained in v1). The result replaces the day's open ATLAS prep tasks; done tasks and manual tasks
stay as they are, so re-running is safe.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from apps.inventory import selectors as inventory
from apps.inventory import services as inventory_services
from apps.menu import selectors as menu

from .. import selectors
from .forecast import MODEL_VERSION

SOURCE = "atlas"


def _qty(value: Decimal) -> str:
    return f"{value.quantize(Decimal(1)) if value >= 10 else value.quantize(Decimal('0.1'))}"


def item_forecast(location: Any, day: date) -> dict[UUID, Decimal]:
    """Menu item id → forecast portions for the whole day."""
    return {
        r.subject_id: r.value
        for r in selectors.forecast_rows(
            location, subject="item", days=[day], model_version=MODEL_VERSION
        ).filter(hour__isnull=True)
        if r.subject_id is not None
    }


def generate_prep_list(location: Any, day: date) -> int:
    """Create or refresh the day's ATLAS prep tasks. Returns the number of tasks on the list."""
    org = location.organization
    portions = item_forecast(location, day)
    preps = inventory.prep_recipes(org)
    usage = inventory.item_recipe_usage(org, portions)
    need: dict[UUID, Decimal] = defaultdict(Decimal)
    sources: dict[UUID, list[tuple[Decimal, UUID]]] = defaultdict(list)
    for item_id, per_portion in usage.items():
        for ing_id, qty in per_portion.items():
            if ing_id in preps:
                need[ing_id] += qty * portions[item_id]
                sources[ing_id].append((portions[item_id], item_id))
    stock = {row.ingredient.id: row for row in inventory.stock_rows(location)}
    names = menu.item_names(org, {i for rows in sources.values() for _, i in rows})
    tasks = []
    for ing_id, needed in need.items():
        row = stock.get(ing_id)
        if row is None:
            continue
        on_hand = max(row.on_hand, Decimal(0))
        short = needed - on_hand
        if short <= 0:
            continue
        unit = row.ingredient.base_unit
        batch = preps[ing_id].yield_quantity
        batches = math.ceil(short / batch) if batch > 0 else 1
        quantity = batch * batches if batch > 0 else short
        top = sorted(sources[ing_id], key=lambda s: -s[0])[:3]
        uses = ", ".join(f"{_qty(n)} {names.get(i, '?')}" for n, i in top)
        note = (
            f"Forecast {_qty(needed)} {unit} for {uses}; {_qty(on_hand)} {unit} on hand → "
            f"{batches} × {_qty(batch)} {unit} batch"
        )
        tasks.append({"ingredient_id": ing_id, "quantity": quantity, "note": note[:200]})
    inventory_services.sync_generated_prep_tasks(
        location=location, business_day=day, source=SOURCE, tasks=tasks
    )
    return len(tasks)
