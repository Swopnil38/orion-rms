"""Partners react to menu and order events (Architecture §5.4: sits above both)."""

from apps.core.events import subscribe
from apps.menu.events import ItemAvailabilityChanged
from apps.orders.events import CheckClosed

from . import services


@subscribe(ItemAvailabilityChanged)
def on_item_availability(event: ItemAvailabilityChanged) -> None:
    services.on_item_availability(
        location_id=event.location_id, item_id=event.item_id, is_86d=event.is_86d
    )


@subscribe(CheckClosed)
def on_check_closed(event: CheckClosed) -> None:
    services.on_check_closed(check_id=event.check_id)
