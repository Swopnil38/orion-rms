"""Executors for AI-SAGE recommendations. Each calls the menu service as the approving person."""

from __future__ import annotations

from typing import Any

from apps.accounts import permissions as perms
from apps.core import errors
from apps.menu import selectors as menu
from apps.menu import services as menu_services

from ..registry import register
from .engineering import price_bounds
from .rewrite import clean_description


@register("sage.price_change", permission=perms.MENU_PRICE_APPROVE)
def apply_price_change(rec: Any, actor: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """MNU-06: set this location's price for the item. The item and the price the suggestion was
    made against come from the recommendation; the approver may only change the new price, and
    only within the rule's bounds. The menu service audits the change."""
    item = menu.get_item(rec.location.organization, rec.payload["item_id"])
    settings = menu.item_settings_for_location(rec.location, [item.id]).get(item.id)
    current = menu.effective_price(item, settings)
    if current != int(rec.payload["current_price"]):
        raise errors.Conflict(
            "The price changed since this was suggested. Dismiss it and review the new numbers.",
            code="stale_price",
        )
    new = payload.get("new_price")
    if isinstance(new, bool) or not isinstance(new, int):
        raise errors.ValidationError(fields={"new_price": ["Enter the new price in cents."]})
    low, high = price_bounds(current)
    if not low <= new <= high:
        raise errors.ValidationError(
            fields={"new_price": [f"Pick a price between {low} and {high} (cents)."]}
        )
    menu_services.set_location_price(item=item, location=rec.location, price=new, actor=actor)
    return {"item_id": str(item.id), "old_price": current, "new_price": new}


@register("sage.description", permission=perms.MENU_EDIT)
def apply_description(rec: Any, actor: Any, payload: dict[str, Any]) -> dict[str, Any]:
    item = menu.get_item(rec.location.organization, rec.payload["item_id"])
    text = clean_description(str(payload.get("description", "")))
    before = item.description
    menu_services.update_item(item=item, data={"description": text}, actor=actor)
    return {"item_id": str(item.id), "previous": before, "description": text}
