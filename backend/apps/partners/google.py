"""Reserve with Google (INT-09): availability, bookings and the feed, on the reservation services.

Google bookings are ordinary ``floor`` reservations with ``source="google"``; this module only
translates, enforces the Google-specific window (service hours, lead time, party size) and keeps
the booking-id/idempotency-token bookkeeping. Capacity and double-booking rules stay in
``floor.services``.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core import errors
from apps.floor import selectors as floor_selectors
from apps.floor import services as floor
from apps.integrations import registry

from . import selectors
from .models import GoogleBooking, JobKind, PartnerConnection, Provider

DEFAULT_OPTIONS: dict[str, Any] = {
    "slot_minutes": 30,
    "service_start": "17:00",
    "service_end": "22:00",
    "max_party_size": 8,
    "lead_minutes": 60,
    "horizon_days": 30,
}

CANCELED = "canceled"  # floor reservation status


def options_for(connection: PartnerConnection) -> dict[str, Any]:
    return DEFAULT_OPTIONS | dict(connection.options or {})


def validate_options(options: dict[str, Any]) -> dict[str, Any]:
    """Reject nonsense before it is saved (called by the API on connection writes)."""
    merged = DEFAULT_OPTIONS | options
    for key in ("slot_minutes", "max_party_size", "lead_minutes", "horizon_days"):
        value = merged[key]
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise errors.ValidationError(fields={"options": [f"{key} must be a positive integer."]})
    if merged["slot_minutes"] % 5 or merged["slot_minutes"] > 240:
        raise errors.ValidationError(fields={"options": ["slot_minutes must be a multiple of 5."]})
    try:
        start = time.fromisoformat(str(merged["service_start"]))
        end = time.fromisoformat(str(merged["service_end"]))
    except ValueError:
        raise errors.ValidationError(fields={"options": ["Use HH:MM for service times."]}) from None
    if end <= start:
        raise errors.ValidationError(
            fields={"options": ["service_end must be after service_start."]}
        )
    return options


def _require_google(connection: PartnerConnection) -> None:
    if connection.provider != Provider.GOOGLE_RESERVE or not connection.enabled:
        raise errors.NotFound()


def _slots_for_day(connection: PartnerConnection, day: date, *, now: datetime) -> list[datetime]:
    opts = options_for(connection)
    tz = ZoneInfo(connection.location.timezone)
    step = timedelta(minutes=int(opts["slot_minutes"]))
    start = datetime.combine(day, time.fromisoformat(str(opts["service_start"])), tzinfo=tz)
    end = datetime.combine(day, time.fromisoformat(str(opts["service_end"])), tzinfo=tz)
    earliest = now + timedelta(minutes=int(opts["lead_minutes"]))
    latest = now + timedelta(days=int(opts["horizon_days"]))
    slots = []
    at = start
    while at < end:
        if earliest <= at <= latest:
            slots.append(at.astimezone(ZoneInfo("UTC")))
        at += step
    return slots


def _slot_open(connection: PartnerConnection, starts_at: datetime, party_size: int) -> bool:
    location = connection.location
    settings = floor.settings_for(location)
    if not settings.max_covers_per_slot:
        return True
    slot = _slot_start(starts_at)
    booked = floor_selectors.covers_in_slot(location, slot, slot + timedelta(minutes=15))
    return booked + party_size <= int(settings.max_covers_per_slot)


def _slot_start(at: datetime) -> datetime:
    return at.replace(minute=at.minute - at.minute % 15, second=0, microsecond=0)


def _check_party(connection: PartnerConnection, party_size: int) -> None:
    max_party = int(options_for(connection)["max_party_size"])
    if party_size < 1 or party_size > max_party:
        raise errors.ValidationError(
            fields={"party_size": [f"Parties of 1 to {max_party} can book online."]}
        )


def availability(
    *, connection: PartnerConnection, day: date, party_size: int, now: datetime | None = None
) -> list[dict[str, Any]]:
    """Open slots on ``day`` for the party (what Google's CheckAvailability returns)."""
    _require_google(connection)
    _check_party(connection, party_size)
    now = now or timezone.now()
    settings = floor.settings_for(connection.location)
    duration = floor.duration_for(settings, party_size)
    return [
        {"starts_at": slot.isoformat(), "duration_minutes": duration}
        for slot in _slots_for_day(connection, day, now=now)
        if _slot_open(connection, slot, party_size)
    ]


def _require_offered_slot(
    connection: PartnerConnection, starts_at: datetime, *, now: datetime
) -> None:
    local = starts_at.astimezone(ZoneInfo(connection.location.timezone))
    if starts_at not in _slots_for_day(connection, local.date(), now=now):
        raise errors.BusinessRuleViolation(
            "That time is not available for online booking.", code="slot_unavailable"
        )


def booking_body(booking: GoogleBooking) -> dict[str, Any]:
    reservation = booking.reservation
    return {
        "booking_id": booking.booking_id,
        "status": reservation.status,
        "starts_at": reservation.starts_at.isoformat(),
        "party_size": reservation.party_size,
        "duration_minutes": reservation.duration_minutes,
    }


@transaction.atomic
def create_booking(
    *,
    connection: PartnerConnection,
    idempotency_token: str,
    starts_at: datetime,
    party_size: int,
    guest_name: str,
    guest_phone: str = "",
    guest_email: str = "",
    notes: str = "",
    now: datetime | None = None,
) -> tuple[GoogleBooking, bool]:
    """Create a reservation for Google. Returns (booking, created); a retried request with the
    same idempotency token returns the original booking."""
    _require_google(connection)
    existing = selectors.google_booking_by_token(connection, idempotency_token)
    if existing is not None:
        return existing, False
    now = now or timezone.now()
    _check_party(connection, party_size)
    _require_offered_slot(connection, starts_at, now=now)
    if not _slot_open(connection, starts_at, party_size):
        raise errors.BusinessRuleViolation("That time is full.", code="slot_full")
    reservation = floor.create_reservation(
        location=connection.location,
        data={
            "party_size": party_size,
            "starts_at": starts_at,
            "guest_name": guest_name,
            "guest_phone": guest_phone,
            "guest_email": guest_email,
            "notes": notes[:500],
            "source": "google",
        },
    )
    try:
        with transaction.atomic():
            booking = GoogleBooking.objects.create(
                organization_id=connection.organization_id,
                location=connection.location,
                connection=connection,
                booking_id=f"gb_{uuid.uuid4().hex[:20]}",
                idempotency_token=idempotency_token,
                reservation=reservation,
            )
    except IntegrityError:  # a concurrent retry won; roll our reservation back with it
        raise errors.Conflict("Retry the request.", code="concurrent_retry") from None
    return booking, True


def _get_booking(connection: PartnerConnection, booking_id: str) -> GoogleBooking:
    _require_google(connection)
    booking = selectors.google_booking(connection, booking_id)
    if booking is None:  # also covers another tenant's booking id: scoped by connection
        raise errors.NotFound("Unknown booking.")
    return booking


def get_booking(*, connection: PartnerConnection, booking_id: str) -> GoogleBooking:
    return _get_booking(connection, booking_id)


@transaction.atomic
def modify_booking(
    *,
    connection: PartnerConnection,
    booking_id: str,
    starts_at: datetime | None = None,
    party_size: int | None = None,
    now: datetime | None = None,
) -> GoogleBooking:
    booking = _get_booking(connection, booking_id)
    reservation = booking.reservation
    new_party = party_size if party_size is not None else reservation.party_size
    new_start = starts_at if starts_at is not None else reservation.starts_at
    _check_party(connection, new_party)
    changed = (new_party, new_start) != (reservation.party_size, reservation.starts_at)
    if changed:
        now = now or timezone.now()
        if starts_at is not None and starts_at != reservation.starts_at:
            _require_offered_slot(connection, starts_at, now=now)
        floor.update_reservation(
            reservation=reservation, data={"party_size": new_party, "starts_at": new_start}
        )
    return selectors.google_booking(connection, booking_id) or booking


@transaction.atomic
def cancel_booking(*, connection: PartnerConnection, booking_id: str) -> GoogleBooking:
    booking = _get_booking(connection, booking_id)
    if booking.reservation.status != CANCELED:
        floor.cancel_reservation(reservation=booking.reservation, reason="Canceled via Google")
    return selectors.google_booking(connection, booking_id) or booking


# --- Feed ----------------------------------------------------------------------------------------


def generate_feed(*, connection: PartnerConnection, now: datetime | None = None) -> dict[str, Any]:
    """Merchant, service and availability feed for the next ``horizon_days`` (INT-09)."""
    _require_google(connection)
    now = now or timezone.now()
    location = connection.location
    opts = options_for(connection)
    settings = floor.settings_for(location)
    cap = int(settings.max_covers_per_slot)
    slots: list[dict[str, Any]] = []
    local_today = now.astimezone(ZoneInfo(location.timezone)).date()
    for offset in range(int(opts["horizon_days"]) + 1):
        for slot in _slots_for_day(connection, local_today + timedelta(days=offset), now=now):
            booked = (
                floor_selectors.covers_in_slot(
                    location,
                    _slot_start(slot),
                    _slot_start(slot) + timedelta(minutes=15),
                )
                if cap
                else 0
            )
            remaining = max(cap - booked, 0) if cap else None
            if remaining == 0:
                continue
            slots.append(
                {
                    "merchant_id": connection.store_id,
                    "service_id": "dining",
                    "start": slot.isoformat(),
                    "duration_minutes": floor.duration_for(settings, 2),
                    "spots_open": remaining,  # null: no per-slot cover limit is set
                }
            )
    return {
        "generated_at": now.isoformat(),
        "merchants": [
            {
                "merchant_id": connection.store_id,
                "name": location.name,
                "address": location.address,
                "telephone": location.phone,
                "timezone": location.timezone,
            }
        ],
        "services": [
            {
                "merchant_id": connection.store_id,
                "service_id": "dining",
                "name": "Dining reservation",
                "max_party_size": int(opts["max_party_size"]),
            }
        ],
        "availability": slots,
    }


def upload_feed(connection: PartnerConnection) -> None:
    """Deliver the feed through the adapter. Raises ``FeedUploadError`` (the job retries)."""
    from . import services

    feed = generate_feed(connection=connection)
    creds = services.credentials_for(connection)
    registry.google_reserve().upload_feed(
        merchant_id=connection.store_id, secret=creds.webhook_secret, feed=feed
    )
    PartnerConnection.objects.filter(pk=connection.pk).update(last_feed_at=timezone.now())


def request_feed(*, connection: PartnerConnection) -> bool:
    """Queue a feed upload unless one is already waiting. Returns whether one was queued."""
    from . import services

    _require_google(connection)
    if selectors.has_pending_job(connection, JobKind.FEED):
        return False
    services.enqueue_job(connection, JobKind.FEED)
    return True
