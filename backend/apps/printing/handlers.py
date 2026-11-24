"""Printing reacts to kitchen events (POS-07: chits print when a KDS station is offline)."""

import logging

from django.utils import timezone

from apps.core.events import subscribe
from apps.kitchen.events import TicketCreated
from apps.tenancy import selectors as tenancy

from . import selectors, services
from .models import PrinterKind

logger = logging.getLogger(__name__)


@subscribe(TicketCreated)
def on_ticket_created(event: TicketCreated) -> None:
    """Print a kitchen chit when no kitchen screen has been seen lately.

    Only when a kitchen printer is set up for the station; a location that runs on KDS screens
    alone is left alone. The dedupe key makes a replayed event print nothing twice.
    """
    location = tenancy.get_location(event.location_id)
    if location is None or tenancy.kds_online(location, now=timezone.now()):
        return
    if (
        selectors.default_printer(location, PrinterKind.KITCHEN, station_id=event.station_id)
        is None
    ):
        return
    services.enqueue_chit(
        location=location,
        ticket_id=event.ticket_id,
        actor=None,
        dedupe_key=f"chit:{event.ticket_id}",
    )
