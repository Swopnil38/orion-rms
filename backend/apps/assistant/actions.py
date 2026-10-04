"""Executors for drafts the assistant creates that no other domain already handles.

Draft purchase orders use ATLAS's ``atlas.purchase_order`` executor. Schedule changes are
applied here, through the staff domain's service, by the person who approves them.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from apps.accounts import permissions as perms
from apps.intelligence.registry import register
from apps.staff import selectors as staff_selectors
from apps.staff import services as staff_services

from .tools import SHIFT_CHANGE_KIND


@register(SHIFT_CHANGE_KIND, permission=perms.STAFF_SCHEDULE)
def apply_shift_change(rec: Any, actor: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """Adds or moves a shift as the approver. New shifts are drafts until the week is
    published (a change to a published week notifies the people affected, as usual)."""
    shift = None
    if payload.get("shift_id"):
        shift = staff_selectors.get_shift(rec.location, payload["shift_id"])
    data: dict[str, Any] = {}
    for key in ("starts_at", "ends_at"):
        if payload.get(key):
            data[key] = datetime.fromisoformat(str(payload[key]))
    if payload.get("role"):
        data["role"] = str(payload["role"])
    if "user_id" in payload:
        data["user_id"] = payload["user_id"]
    saved = staff_services.save_shift(location=rec.location, data=data, actor=actor, shift=shift)
    return {"shift_id": str(saved.id), "status": saved.status}
