"""The display follows the check it was given: any change to that check refreshes the screen."""

from __future__ import annotations

from typing import Any

from apps.core import realtime
from apps.core.events import subscribe
from apps.orders.events import CheckChanged, CheckClosed, CheckReopened, CheckVoided

from .models import CustomerDisplay


def refresh(event: Any) -> None:
    if CustomerDisplay.objects.filter(
        organization_id=event.organization_id,
        location_id=event.location_id,
        check_ref_id=event.check_id,
    ).exists():
        realtime.broadcast(event.location_id, "display", "display.updated", {})


for _event in (CheckChanged, CheckClosed, CheckReopened, CheckVoided):
    subscribe(_event)(refresh)
