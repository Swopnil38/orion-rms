"""Deposit holds follow the reservation: no-shows forfeit them, everything else releases them."""

from apps.core.events import subscribe
from apps.floor.events import ReservationChanged

from . import services


@subscribe(ReservationChanged)
def on_reservation_changed(event: ReservationChanged) -> None:
    services.settle_deposit_for_status(
        reservation_id=event.reservation_id, location_id=event.location_id, status=event.status
    )
