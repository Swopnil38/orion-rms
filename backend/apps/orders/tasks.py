from decimal import Decimal
from typing import Any
from uuid import UUID

from celery import shared_task

from apps.inventory import services as inventory
from apps.tenancy import selectors as tenancy

from . import selectors, services


def _location(location_id: str) -> Any:
    location = tenancy.get_location(UUID(location_id))
    if location is None:
        raise LookupError(location_id)
    return location


@shared_task(acks_late=True, bind=True, max_retries=5)
def deplete_inventory(self, location_id: str, item_ids: list[str]) -> int:
    """Deplete stock for sent items (INV-03). Idempotent per (order item, ingredient)."""
    try:
        location = _location(location_id)
        lines = [
            inventory.SaleLine(
                source_id=item.id,
                item_id=item.item_id,
                quantity=Decimal(item.quantity),
                option_ids=[UUID(m["option_id"]) for m in item.modifiers],
            )
            for item in selectors.items_by_ids(location, [UUID(i) for i in item_ids])
        ]
        return inventory.deplete_for_sale(location=location, lines=lines)
    except Exception as exc:
        raise self.retry(exc=exc, countdown=2 ** (self.request.retries + 2)) from exc


@shared_task(acks_late=True, bind=True, max_retries=5)
def reverse_inventory(self, location_id: str, item_id: str) -> int:
    try:
        location = _location(location_id)
        return inventory.reverse_sale(location=location, source_id=UUID(item_id))
    except Exception as exc:
        raise self.retry(exc=exc, countdown=2 ** (self.request.retries + 2)) from exc


@shared_task(acks_late=True)
def fire_due_courses() -> int:
    return services.fire_due_items()
