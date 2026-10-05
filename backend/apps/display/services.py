"""Presenting a check on the customer display (POS-11)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from apps.core import realtime
from apps.orders import selectors as orders

from .models import CustomerDisplay

CLOSED = "closed"  # orders.CheckStatus.CLOSED; another app's models are not imported


@transaction.atomic
def present_check(*, location: Any, check_id: UUID | None) -> CustomerDisplay:
    """Show ``check_id`` on the location's display, or clear it with ``None``.

    The check must belong to the location (404 otherwise). Clearing leaves a just-paid check in
    place so the customer still sees the thank-you; the selector turns it idle after a few
    seconds. Idempotent: presenting the same check again changes nothing but the timestamp.
    """
    check = orders.get_check(location, check_id) if check_id is not None else None
    row, _ = CustomerDisplay.objects.select_for_update().get_or_create(
        organization_id=location.organization_id,
        location=location,
        defaults={"presented_at": timezone.now()},
    )
    if check is not None:
        row.check_ref = check
    elif row.check_ref_id is not None:
        current = orders.get_check(location, row.check_ref_id)
        if current.status != CLOSED:
            row.check_ref = None
    row.presented_at = timezone.now()
    row.save()
    realtime.broadcast(location.id, "display", "display.updated", {})
    return row
