"""Demo Bistro menu: menus, categories, items, modifiers and tax categories."""

from __future__ import annotations

from typing import Any

from apps.menu import selectors as menu_selectors
from apps.menu import services as menu

# (category, colour, [(name, price cents, station, course, allergens, dietary, modifiers)])
ITEMS: list[tuple[str, int, list[tuple[str, int, str, str, list[str], list[str], list[str]]]]] = [
    (
        "Starters",
        1,
        [
            ("Tomato soup", 850, "saute", "starter", ["milk", "celery"], ["vegetarian"], []),
            (
                "Crispy calamari",
                1350,
                "fry",
                "starter",
                ["molluscs", "gluten", "eggs"],
                [],
                ["Dip"],
            ),
            (
                "Caesar salad",
                1150,
                "cold",
                "starter",
                ["eggs", "fish", "milk", "gluten"],
                [],
                ["Add protein"],
            ),
            ("Hummus & flatbread", 950, "cold", "starter", ["sesame", "gluten"], ["vegan"], []),
        ],
    ),
    (
        "Mains",
        4,
        [
            (
                "Bistro burger",
                1650,
                "grill",
                "main",
                ["gluten", "milk", "sesame"],
                [],
                ["Temperature", "Extras"],
            ),
            ("Ribeye steak", 3400, "grill", "main", [], ["gluten_free"], ["Temperature", "Side"]),
            ("Fish & chips", 1850, "fry", "main", ["fish", "gluten"], [], []),
            (
                "Mushroom risotto",
                1700,
                "saute",
                "main",
                ["milk", "celery"],
                ["vegetarian", "gluten_free"],
                [],
            ),
            ("Roast chicken", 2100, "grill", "main", [], ["gluten_free", "halal"], ["Side"]),
        ],
    ),
    (
        "Desserts",
        7,
        [
            (
                "Chocolate fondant",
                900,
                "pastry",
                "dessert",
                ["eggs", "milk", "gluten"],
                ["vegetarian"],
                [],
            ),
            (
                "Lemon tart",
                850,
                "pastry",
                "dessert",
                ["eggs", "milk", "gluten"],
                ["vegetarian"],
                [],
            ),
            ("Sorbet", 650, "pastry", "dessert", [], ["vegan", "gluten_free"], []),
        ],
    ),
    (
        "Drinks",
        10,
        [
            ("Lemonade", 450, "bar", "drink", [], ["vegan"], []),
            ("Espresso", 350, "bar", "drink", [], ["vegan"], []),
            ("House red (glass)", 1100, "bar", "drink", ["sulphites"], ["vegan"], []),
            ("Draft lager", 800, "bar", "drink", ["gluten"], ["vegan"], []),
        ],
    ),
]

GROUPS: list[tuple[str, int, int, list[tuple[str, int]]]] = [
    ("Temperature", 1, 1, [("Rare", 0), ("Medium rare", 0), ("Medium", 0), ("Well done", 0)]),
    (
        "Extras",
        0,
        0,
        [("Bacon", 250), ("Cheddar", 150), ("No onions", 0), ("Gluten-free bun", 200)],
    ),
    ("Side", 1, 1, [("Fries", 0), ("Mash", 0), ("Green salad", 0)]),
    ("Dip", 1, 1, [("Aioli", 0), ("Sweet chili", 0)]),
    ("Add protein", 0, 1, [("Chicken", 500), ("Shrimp", 700)]),
]


def seed_menu(org: Any, location: Any) -> dict[str, Any]:
    """Create the demo menu once; returns items by name."""
    existing = {i.name: i for i in menu_selectors.items(org)}
    if existing:
        return existing
    # Nepal: 13% VAT is an editable starting point, not tax advice; elsewhere keep US demo rates.
    nepal = location.currency == "NPR"
    food = menu.save_tax_category(
        organization=org, location=location, name="Food", rate_bp=1300 if nepal else 875
    )
    drink = menu.save_tax_category(
        organization=org, location=location, name="Alcohol", rate_bp=1300 if nepal else 1000
    )
    groups = {
        name: menu.save_modifier_group(
            organization=org,
            data={
                "name": name,
                "min_select": lo,
                "max_select": hi,
                "options": [{"name": n, "price_delta": d} for n, d in opts],
            },
        )
        for name, lo, hi, opts in GROUPS
    }
    dinner = menu.create_menu(organization=org, name="All day")
    menu.set_menu_availability(menu=dinner, location=location, offered=True, windows=[])
    items: dict[str, Any] = {}
    for cat_order, (cat_name, colour, rows) in enumerate(ITEMS):
        cat = menu.create_category(
            organization=org,
            menu_id=dinner.id,
            name=cat_name,
            sort_order=cat_order,
            color_index=colour,
        )
        for order, (name, price, station, course, allergens, dietary, mods) in enumerate(rows):
            tax = drink if name in ("House red (glass)", "Draft lager") else food
            items[name] = menu.create_item(
                organization=org,
                data={
                    "category_id": cat.id,
                    "name": name,
                    "price": price,
                    "tax_category_id": tax.id,
                    "station": station,
                    "course": course,
                    "allergens": allergens,
                    "dietary_tags": dietary,
                    "sort_order": order,
                    "modifier_group_ids": [groups[g].id for g in mods],
                },
            )
    return items
