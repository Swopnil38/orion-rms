"""Kitchen reacts to order events (Architecture §5.4: kitchen sits above orders)."""

import logging

from apps.core.events import subscribe
from apps.orders.events import OrderItemsSent, OrderItemVoided
from apps.tenancy import selectors as tenancy

from . import services

logger = logging.getLogger(__name__)


@subscribe(OrderItemsSent)
def on_items_sent(event: OrderItemsSent) -> None:
    location = tenancy.get_location(event.location_id)
    if location is not None:
        services.create_tickets(
            location=location,
            check_id=event.check_id,
            item_ids=list(event.item_ids),
            batch_id=event.event_id,
        )


@subscribe(OrderItemVoided)
def on_item_voided(event: OrderItemVoided) -> None:
    location = tenancy.get_location(event.location_id)
    if location is not None and event.was_sent:
        services.void_items(location=location, order_item_ids=[event.item_id])
