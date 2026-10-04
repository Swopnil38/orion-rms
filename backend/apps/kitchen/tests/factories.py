from __future__ import annotations

from typing import Any

from apps.kitchen import services
from apps.kitchen.models import Station


def make_stations(tenant: Any, *, expo: bool = True) -> dict[str, Station]:
    loc = tenant.location
    out = {
        "grill": services.save_station(location=loc, data={"name": "Grill", "routes": ["grill"]}),
        "fry": services.save_station(location=loc, data={"name": "Fry", "routes": ["fry"]}),
        "bar": services.save_station(location=loc, data={"name": "Bar", "routes": ["bar"]}),
    }
    if expo:
        out["expo"] = services.save_station(
            location=loc, data={"name": "Expo", "is_expo": True, "sort_order": 9}
        )
    return out
