from __future__ import annotations

from typing import Any

from apps.floor import services
from apps.floor.models import FloorPlan, Table


def make_floor(tenant: Any, n: int = 6) -> tuple[FloorPlan, dict[str, Table]]:
    plan = services.save_floor_plan(location=tenant.location, name="Main room")
    rows = [
        {"name": str(i), "seats_min": 1, "seats_max": 4 if i < 5 else 6, "x": 100 * i, "y": 100}
        for i in range(1, n + 1)
    ]
    tables = services.save_layout(plan=plan, tables=rows)
    return plan, {t.name: t for t in tables}
