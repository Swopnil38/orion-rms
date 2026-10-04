"""Demo Bistro inventory: zones, a supplier, ingredients with stock, and recipes."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from apps.inventory import selectors as inventory_selectors
from apps.inventory import services as inventory

# name, category, unit, zone, unit cost (cents per base unit), on hand, par, reorder point
INGREDIENTS: list[tuple[str, str, str, str, str, int, int, int]] = [
    ("Ground beef", "protein", "g", "Walk-in", "1.6", 12_000, 15_000, 6_000),
    ("Ribeye", "protein", "g", "Walk-in", "4.2", 8_000, 10_000, 4_000),
    ("Chicken (whole)", "protein", "each", "Walk-in", "900", 12, 15, 5),
    ("Cod fillet", "protein", "g", "Walk-in", "2.4", 6_000, 8_000, 3_000),
    ("Squid", "protein", "g", "Freezer", "1.9", 5_000, 6_000, 2_000),
    ("Brioche bun", "dry", "each", "Dry store", "55", 60, 80, 30),
    ("Potato", "produce", "g", "Dry store", "0.18", 40_000, 50_000, 15_000),
    ("Onion", "produce", "g", "Dry store", "0.22", 10_000, 12_000, 4_000),
    ("Tomato", "produce", "g", "Walk-in", "0.45", 8_000, 10_000, 3_000),
    ("Romaine", "produce", "g", "Walk-in", "0.6", 3_000, 4_000, 1_500),
    ("Arborio rice", "dry", "g", "Dry store", "0.5", 5_000, 6_000, 2_000),
    ("Mushrooms", "produce", "g", "Walk-in", "1.1", 3_000, 4_000, 1_500),
    ("Cheddar", "dairy", "g", "Walk-in", "1.3", 2_000, 3_000, 1_000),
    ("Bacon", "protein", "g", "Walk-in", "1.5", 3_000, 4_000, 1_500),
    ("Butter", "dairy", "g", "Walk-in", "1.0", 4_000, 5_000, 2_000),
    ("Flour", "dry", "g", "Dry store", "0.12", 20_000, 25_000, 8_000),
    ("Lemons", "produce", "each", "Walk-in", "35", 40, 60, 20),
    ("Coffee beans", "beverage", "g", "Dry store", "2.5", 3_000, 4_000, 1_000),
]

RECIPES: dict[str, list[tuple[str, int | str, str]]] = {
    "Bistro burger": [("Ground beef", 180, "0.9"), ("Brioche bun", 1, "1"), ("Onion", 20, "0.9")],
    "Ribeye steak": [("Ribeye", 300, "0.95"), ("Butter", 20, "1")],
    "Fish & chips": [("Cod fillet", 200, "0.95"), ("Potato", 250, "0.8"), ("Flour", 40, "1")],
    "Mushroom risotto": [("Arborio rice", 90, "1"), ("Mushrooms", 120, "0.9"), ("Butter", 25, "1")],
    "Roast chicken": [("Chicken (whole)", "0.5", "1")],  # half a bird per portion
    "Crispy calamari": [("Squid", 150, "0.85"), ("Flour", 30, "1")],
    "Caesar salad": [("Romaine", 120, "0.85")],
    "Tomato soup": [("Tomato", 250, "0.9"), ("Onion", 40, "0.9")],
    "Espresso": [("Coffee beans", 18, "1")],
}


def seed_inventory(org: Any, location: Any, items: dict[str, Any]) -> None:
    if inventory_selectors.ingredients(org).exists():
        return
    zones = {
        name: inventory.save_zone(location=location, name=name, sort_order=i)
        for i, name in enumerate(("Walk-in", "Freezer", "Dry store", "Bar"))
    }
    supplier = inventory.save_supplier(
        organization=org,
        data={
            "name": "Harbor Food Supply",
            "contact_name": "Pat Rivera",
            "email": "orders@harbor-food.example",
            "lead_time_days": 2,
            "minimum_order": 15_000,
            "order_days": [0, 3],
        },
    )
    ingredients: dict[str, Any] = {}
    receipt_lines = []
    for name, category, unit, zone, cost, on_hand, par, reorder in INGREDIENTS:
        ing = inventory.save_ingredient(
            organization=org,
            data={
                "name": name,
                "category": category,
                "base_unit": unit,
                "preferred_supplier_id": supplier.id,
            },
        )
        ingredients[name] = ing
        inventory.set_stock_settings(
            ingredient=ing,
            location=location,
            data={
                "storage_zone_id": zones[zone].id,
                "par_level": Decimal(par),
                "reorder_point": Decimal(reorder),
            },
        )
        # Opening stock received at a cost per base unit; express as cents per 1000 units to keep
        # integer prices, using a purchase unit of 1000 base units (or 1 for "each").
        per = Decimal(1000) if unit != "each" else Decimal(1)
        unit_id = None
        if unit != "each":
            inventory.save_ingredient(
                organization=org,
                ingredient=ing,
                data={"purchase_units": [{"name": f"1 k{unit}", "base_quantity": per}]},
            )
            unit_id = ing.purchase_units.get().id
        receipt_lines.append(
            {
                "ingredient_id": ing.id,
                "purchase_unit_id": unit_id,
                "quantity": Decimal(on_hand) / per,
                "unit_price": int(Decimal(cost) * per),
            }
        )
    inventory.receive(
        location=location, supplier_id=supplier.id, lines=receipt_lines, notes="Opening stock"
    )
    for item_name, lines in RECIPES.items():
        item = items.get(item_name)
        if item is None:
            continue
        inventory.save_recipe(
            organization=org,
            item_id=item.id,
            lines=[
                {
                    "ingredient_id": ingredients[ing].id,
                    "quantity": Decimal(str(qty)),
                    "yield_factor": Decimal(y),
                }
                for ing, qty, y in lines
            ],
        )
