"""Domain events become webhook deliveries (INT-10). Payloads are thin: ids and the money or
state that changed, never guest names or contact details; consumers fetch detail over REST."""

from __future__ import annotations

from typing import Any

from apps.core.events import DomainEvent, subscribe
from apps.inventory.events import StockBelowReorderPoint
from apps.menu.events import ItemAvailabilityChanged
from apps.orders.events import CheckClosed
from apps.payments.events import PaymentRefunded, PaymentSucceeded

from . import services, tasks


def _emit(event: DomainEvent, event_type: str, data: dict[str, Any]) -> None:
    ids = services.queue_event(
        organization_id=event.organization_id,  # type: ignore[attr-defined]
        event_type=event_type,
        event_id=event.event_id,
        data=data,
    )
    for delivery_id in ids:
        tasks.deliver_webhook.delay(str(delivery_id))


@subscribe(CheckClosed)
def on_check_closed(event: CheckClosed) -> None:
    _emit(
        event,
        "check.closed",
        {
            "location_id": str(event.location_id),
            "check_id": str(event.check_id),
            "total": event.total,
        },
    )


@subscribe(PaymentSucceeded)
def on_payment_succeeded(event: PaymentSucceeded) -> None:
    _emit(
        event,
        "payment.succeeded",
        {
            "location_id": str(event.location_id),
            "check_id": str(event.check_id),
            "payment_id": str(event.payment_id),
            "tender": event.tender,
            "amount": event.amount,
            "tip": event.tip,
        },
    )


@subscribe(PaymentRefunded)
def on_payment_refunded(event: PaymentRefunded) -> None:
    _emit(
        event,
        "payment.refunded",
        {
            "location_id": str(event.location_id),
            "check_id": str(event.check_id),
            "payment_id": str(event.payment_id),
            "refund_id": str(event.refund_id),
            "amount": event.amount,
        },
    )


@subscribe(ItemAvailabilityChanged)
def on_item_availability_changed(event: ItemAvailabilityChanged) -> None:
    _emit(
        event,
        "menu.item_availability_changed",
        {
            "location_id": str(event.location_id),
            "item_id": str(event.item_id),
            "is_86d": event.is_86d,
        },
    )


@subscribe(StockBelowReorderPoint)
def on_stock_low(event: StockBelowReorderPoint) -> None:
    _emit(
        event,
        "inventory.stock_low",
        {
            "location_id": str(event.location_id),
            "ingredient_id": str(event.ingredient_id),
            "on_hand": str(event.on_hand),
            "reorder_point": str(event.reorder_point),
        },
    )
