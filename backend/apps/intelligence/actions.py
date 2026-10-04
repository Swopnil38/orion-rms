"""Executors for approvable recommendations. Each calls the owning domain's service."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from apps.accounts import permissions as perms
from apps.core import errors
from apps.inventory import services as inventory
from apps.orders import selectors as orders_selectors
from apps.orders import services as orders

from .registry import register


@register("atlas.purchase_order", permission=perms.INVENTORY_PURCHASE)
def create_suggested_po(rec: Any, actor: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """Approving a suggested order creates a draft PO the buyer can still edit and send."""
    lines = [
        {
            "ingredient_id": line["ingredient_id"],
            "purchase_unit_id": line.get("purchase_unit_id"),
            "quantity": Decimal(str(line["quantity"])),
            "unit_price": int(line.get("unit_price", 0)),
        }
        for line in payload.get("lines", [])
        if Decimal(str(line.get("quantity", "0"))) > 0
    ]
    if not lines:
        raise errors.ValidationError(fields={"lines": ["Keep at least one line to order."]})
    order = inventory.create_purchase_order(
        location=rec.location,
        supplier_id=payload["supplier_id"],
        lines=lines,
        notes="Suggested by ORION from forecast usage.",
        source="suggested",
        actor=actor,
    )
    return {"purchase_order_id": str(order.id), "number": order.number}


@register("nexus.fire_course", permission=perms.ORDERS_CREATE)
def fire_suggested_course(rec: Any, actor: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """KDS-07: approving a pacing suggestion fires that course, as the approver.

    The check and course always come from the recommendation itself, never the approver's
    payload, so an approval can only do what the suggestion said."""
    check = orders_selectors.get_check(rec.location, rec.payload["check_id"])
    course = str(rec.payload["course"])
    waiting = orders_selectors.active_items(check).filter(
        course=course, status__in=("unsent", "held")
    )
    if check.status != "open" or not waiting.exists():
        raise errors.BusinessRuleViolation(
            f"The {course} course was already fired or the check is closed.",
            code="already_fired",
        )
    count = waiting.count()
    orders.fire_course(check=check, course=course, actor=actor)
    return {"check_id": str(check.id), "course": course, "fired_items": count}
