"""Build menu fixtures through the services, for menu tests and for higher apps' tests."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from apps.menu import services
from apps.menu.models import Category, Item, Menu, ModifierGroup, TaxCategory


@dataclass
class DemoMenu:
    menu: Menu
    category: Category
    tax: TaxCategory
    burger: Item
    fries: Item
    soda: Item
    temp: ModifierGroup
    extras: ModifierGroup


def make_menu(tenant: Any, *, rate_bp: int = 875) -> DemoMenu:
    org, location = tenant.org, tenant.location
    menu = services.create_menu(organization=org, name="Dinner")
    services.set_menu_availability(menu=menu, location=location, offered=True, windows=[])
    category = services.create_category(organization=org, menu_id=menu.id, name="Mains")
    tax = services.save_tax_category(
        organization=org, location=location, name="Food", rate_bp=rate_bp
    )
    temp = services.save_modifier_group(
        organization=org,
        data={
            "name": "Temperature",
            "min_select": 1,
            "max_select": 1,
            "options": [{"name": "Rare"}, {"name": "Medium rare"}, {"name": "Well done"}],
        },
    )
    extras = services.save_modifier_group(
        organization=org,
        data={
            "name": "Extras",
            "min_select": 0,
            "max_select": 0,
            "options": [{"name": "Bacon", "price_delta": 250}, {"name": "No onions"}],
        },
    )
    burger = services.create_item(
        organization=org,
        data={
            "category_id": category.id,
            "name": "Burger",
            "price": 1650,
            "tax_category_id": tax.id,
            "station": "grill",
            "course": "main",
            "allergens": ["gluten", "milk"],
            "modifier_group_ids": [temp.id, extras.id],
        },
    )
    fries = services.create_item(
        organization=org,
        data={
            "category_id": category.id,
            "name": "Fries",
            "price": 595,
            "tax_category_id": tax.id,
            "station": "fry",
            "course": "starter",
        },
    )
    soda = services.create_item(
        organization=org,
        data={
            "category_id": category.id,
            "name": "Soda",
            "price": 300,
            "tax_category_id": tax.id,
            "station": "bar",
            "course": "drink",
        },
    )
    return DemoMenu(menu, category, tax, burger, fries, soda, temp, extras)


def option(group: ModifierGroup, name: str) -> Any:
    return group.options.get(name=name)
