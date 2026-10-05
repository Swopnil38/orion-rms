"""Event-sourced alerts for the feed (PLT-07)."""

from django.utils import timezone

from apps.accounts import permissions as perms
from apps.core.events import subscribe
from apps.engagement.events import FeedbackReceived
from apps.floor.events import ReservationChanged
from apps.inventory import selectors as inventory
from apps.inventory.events import StockBelowReorderPoint
from apps.kitchen.events import TicketCompleted
from apps.tenancy import selectors as tenancy

from . import services
from .host import rules as host
from .nexus import rules as nexus


@subscribe(TicketCompleted)
def on_ticket_completed(event: TicketCompleted) -> None:
    """A bumped ticket is no longer late (AI-NEXUS)."""
    location = tenancy.get_location(event.location_id)
    if location is not None:
        services.expire_resolved(location=location, dedupe_keys=[nexus.late_key(event.ticket_id)])


@subscribe(ReservationChanged)
def on_reservation_changed(event: ReservationChanged) -> None:
    """Score a booking for today as soon as it's made or changed (AI-HOST no-show risk)."""
    location = tenancy.get_location(event.location_id)
    if location is not None:
        host.on_reservation_changed(location, event.reservation_id, timezone.now())


@subscribe(StockBelowReorderPoint)
def on_low_stock(event: StockBelowReorderPoint) -> None:
    location = tenancy.get_location(event.location_id)
    if location is None:
        return
    ingredient = inventory.ingredient_by_id(event.ingredient_id)
    services.recommend(
        location=location,
        domain="operations",
        kind="inventory.low_stock",
        severity="warning",
        title=f"{ingredient.name} is below its reorder point",
        explanation=(
            f"On hand is {event.on_hand.normalize():f} {ingredient.base_unit}; the reorder point "
            f"is {event.reorder_point.normalize():f}. Order more or adjust the reorder point."
        ),
        evidence={"on_hand": str(event.on_hand), "reorder_point": str(event.reorder_point)},
        view_permission=perms.INVENTORY_VIEW,
        model_version="rule-reorder-point-v1",
        # One alert per ingredient per day, so a dismissal holds for the day.
        dedupe_key=f"low_stock:{event.ingredient_id}:{timezone.localdate().isoformat()}",
        source="event",
    )


@subscribe(FeedbackReceived)
def on_feedback_received(event: FeedbackReceived) -> None:
    """A low survey score is an alert for the managers (GST-05). The guest's comment is never
    copied into the alert: it is untrusted text and stays in the feedback list."""
    if not event.low:
        return
    location = tenancy.get_location(event.location_id)
    if location is None:
        return
    services.recommend(
        location=location,
        domain="pulse",
        kind="pulse.low_feedback",
        severity="warning",
        title=f"A guest rated their visit {event.rating} of 5",
        explanation=(
            f"A guest scored their visit {event.rating} out of 5, at or below your alert level. "
            "Read what they wrote under Feedback and follow up while it is fresh."
        ),
        evidence={"feedback_id": str(event.feedback_id), "rating": event.rating},
        view_permission=perms.FEEDBACK_VIEW,
        model_version="pulse-rules-v1",
        dedupe_key=f"pulse:low_feedback:{event.feedback_id}",
        source="event",
    )
