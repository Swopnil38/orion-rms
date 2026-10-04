"""Demo cash drawers."""

from typing import Any

from apps.payments import selectors, services


def seed_payments(location: Any) -> None:
    existing = {d.name for d in selectors.drawers(location)}
    for name in ("Front drawer", "Bar drawer"):
        if name not in existing:
            services.save_drawer(location=location, name=name)
