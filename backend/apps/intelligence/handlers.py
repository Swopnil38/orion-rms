"""Event-sourced alerts for the feed (PLT-07)."""

from django.utils import timezone

from apps.accounts import permissions as perms
from apps.core.events import subscribe
from apps.inventory import selectors as inventory
from apps.inventory.events import StockBelowReorderPoint
from apps.tenancy import selectors as tenancy

from . import services


@subscribe(StockBelowReorderPoint)
def on_low_stock(event: StockBelowReorderPoint) -> None:
    location = tenancy.get_location(event.location_id)
    if location is None:
        return
    ingredient = inventory.ingredient_by_id(event.ingredient_id)
    services.recommend(
        location=location,
        domain="operations",
        kind="inventory.low_stock",
        severity="warning",
        title=f"{ingredient.name} is below its reorder point",
        explanation=(
            f"On hand is {event.on_hand.normalize():f} {ingredient.base_unit}; the reorder point "
            f"is {event.reorder_point.normalize():f}. Order more or adjust the reorder point."
        ),
        evidence={"on_hand": str(event.on_hand), "reorder_point": str(event.reorder_point)},
        view_permission=perms.INVENTORY_VIEW,
        model_version="rule-reorder-point-v1",
        # One alert per ingredient per day, so a dismissal holds for the day.
        dedupe_key=f"low_stock:{event.ingredient_id}:{timezone.localdate().isoformat()}",
        source="event",
    )
