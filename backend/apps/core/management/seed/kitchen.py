"""Demo kitchen stations."""

from typing import Any

from apps.kitchen import selectors, services

STATIONS = [
    {"name": "Grill", "routes": ["grill"], "sort_order": 1},
    {"name": "Fry", "routes": ["fry"], "sort_order": 2},
    {"name": "Sauté", "routes": ["saute"], "sort_order": 3},
    {"name": "Cold & pastry", "routes": ["cold", "pastry"], "sort_order": 4},
    {"name": "Bar", "routes": ["bar"], "sort_order": 5},
    {"name": "Expo", "routes": [], "is_expo": True, "sort_order": 9},
]


def seed_kitchen(location: Any) -> None:
    existing = {s.name for s in selectors.stations(location)}
    for data in STATIONS:
        if data["name"] not in existing:
            services.save_station(location=location, data=data)
