from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from apps.inventory import services
from apps.inventory.models import Ingredient, Supplier
from apps.menu.tests.factories import DemoMenu, make_menu


@dataclass
class Kitchen:
    menu: DemoMenu
    supplier: Supplier
    beef: Ingredient
    bun: Ingredient
    bacon: Ingredient
    onion: Ingredient
    potato: Ingredient


def make_kitchen(tenant: Any) -> Kitchen:
    """Ingredients, a supplier, and recipes for the demo burger and fries."""
    org = tenant.org
    m = make_menu(tenant)
    supplier = services.save_supplier(
        organization=org,
        data={"name": "Fresh Foods", "email": "orders@fresh.example", "lead_time_days": 2},
    )
    beef = services.save_ingredient(
        organization=org,
        data={
            "name": "Ground beef",
            "category": "protein",
            "base_unit": "g",
            "purchase_units": [{"name": "5 kg case", "base_quantity": Decimal(5000)}],
        },
    )
    bun = services.save_ingredient(
        organization=org, data={"name": "Brioche bun", "base_unit": "each"}
    )
    bacon = services.save_ingredient(organization=org, data={"name": "Bacon", "base_unit": "g"})
    onion = services.save_ingredient(organization=org, data={"name": "Onion", "base_unit": "g"})
    potato = services.save_ingredient(organization=org, data={"name": "Potato", "base_unit": "g"})
    services.save_recipe(
        organization=org,
        item_id=m.burger.id,
        lines=[
            {"ingredient_id": beef.id, "quantity": Decimal(180), "yield_factor": Decimal("0.9")},
            {"ingredient_id": bun.id, "quantity": Decimal(1)},
            {"ingredient_id": onion.id, "quantity": Decimal(20)},
        ],
    )
    services.save_recipe(
        organization=org,
        item_id=m.fries.id,
        lines=[
            {"ingredient_id": potato.id, "quantity": Decimal(200), "yield_factor": Decimal("0.8")}
        ],
    )
    services.set_modifier_adjustments(
        organization=org,
        option_id=m.extras.options.get(name="Bacon").id,
        adjustments=[{"ingredient_id": bacon.id, "quantity": Decimal(30)}],
    )
    services.set_modifier_adjustments(
        organization=org,
        option_id=m.extras.options.get(name="No onions").id,
        adjustments=[{"ingredient_id": onion.id, "quantity": Decimal(-20)}],
    )
    return Kitchen(m, supplier, beef, bun, bacon, onion, potato)


def stock_up(tenant: Any, ingredient: Ingredient, quantity: int, unit_price: int) -> None:
    """Receive ``quantity`` base units at ``unit_price`` cents per base unit."""
    services.receive(
        location=tenant.location,
        lines=[
            {
                "ingredient_id": ingredient.id,
                "quantity": Decimal(quantity),
                "unit_price": unit_price,
            }
        ],
    )
