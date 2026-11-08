"""Public guest surfaces, write side: online booking (FOH-05) and QR table ordering and pay
(FOH-06).

Every entry point resolves its tenant from a location slug or a verified signed token first, then
scopes each query by that location. Nothing here trusts a client-supplied id on its own, and no
response carries another guest's data (names, phones, emails, cards).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from django.conf import settings as django_settings
from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.core import errors
from apps.core.ids import uuid7
from apps.floor import selectors as floor
from apps.floor import services as floor_services
from apps.integrations import registry
from apps.notifications import services as notifications
from apps.orders import selectors as orders_selectors
from apps.orders import services as orders
from apps.payments import receipts
from apps.payments import selectors as payment_selectors
from apps.payments import services as payments
from apps.tenancy import selectors as tenancy

from . import selectors, tokens
from .models import (
    DepositHold,
    DepositStatus,
    GuestOrder,
    GuestOrderStatus,
    PublicSettings,
)

logger = logging.getLogger(__name__)

# A Stripe authorization hold lapses after about 7 days, so deposits are only offered for
# bookings that start sooner than that.
DEPOSIT_HOLD_MAX_DAYS = 7
DEPOSIT_PENDING_MINUTES = 15
QR_TOKEN_DAYS = 365
MAX_CART_LINES = 20
MAX_LINE_QUANTITY = 20
MAX_NOTE = 300
# Reservation statuses (apps.floor owns the model; its statuses are plain strings here).
HELD_STATUSES = ("booked", "confirmed")
ACTIVE_RESERVATION = ("booked", "confirmed", "arrived", "seated")


# =================================================================================================
# Settings (staff side)
# =================================================================================================

SETTINGS_FIELDS = (
    "booking_enabled",
    "booking_max_days_ahead",
    "booking_min_notice_minutes",
    "booking_party_size_max",
    "booking_slot_minutes",
    "booking_first_slot",
    "booking_last_slot",
    "booking_closed_weekdays",
    "require_captcha",
    "cancellation_policy",
    "cancel_cutoff_hours",
    "deposit_per_cover",
    "deposit_min_party_size",
    "deposit_dates",
    "qr_ordering_enabled",
    "qr_payment_enabled",
    "qr_auto_send",
)


def settings_for(location: Any) -> PublicSettings:
    found, _ = PublicSettings.objects.get_or_create(
        location=location, defaults={"organization_id": location.organization_id}
    )
    return found


def _settings_view(config: PublicSettings) -> dict[str, Any]:
    """Settings as JSON-safe values (for the audit trail)."""

    def plain(value: Any) -> Any:
        if isinstance(value, (list, tuple)):
            return [plain(v) for v in value]
        return value.isoformat() if hasattr(value, "isoformat") else value

    return {
        "public_slug": config.public_slug,
        **{f: plain(getattr(config, f)) for f in SETTINGS_FIELDS},
        "qr_token_version": config.qr_token_version,
    }


@transaction.atomic
def update_settings(*, location: Any, data: dict[str, Any], actor: Any) -> PublicSettings:
    config = PublicSettings.objects.select_for_update().get(pk=settings_for(location).pk)
    before = _settings_view(config)
    if "public_slug" in data:
        slug = (data["public_slug"] or "").strip().lower() or None
        if slug and PublicSettings.objects.filter(public_slug=slug).exclude(pk=config.pk).exists():
            raise errors.Conflict(
                "That public address is taken. Pick another.",
                code="slug_taken",
                fields={"public_slug": ["Already in use."]},
            )
        config.public_slug = slug
    for key in SETTINGS_FIELDS:
        if key in data:
            setattr(config, key, data[key])
    problems: dict[str, list[str]] = {}
    if config.booking_first_slot > config.booking_last_slot:
        problems["booking_last_slot"] = ["The last slot must not be before the first."]
    if not 5 <= config.booking_slot_minutes <= 240:
        problems["booking_slot_minutes"] = ["Between 5 and 240 minutes."]
    if any(not 0 <= d <= 6 for d in config.booking_closed_weekdays):
        problems["booking_closed_weekdays"] = ["Weekdays are 0 (Monday) to 6 (Sunday)."]
    if config.booking_enabled and not config.public_slug:
        problems["public_slug"] = ["Pick a public address before turning booking on."]
    if int(config.deposit_per_cover) < 0:
        problems["deposit_per_cover"] = ["Cannot be negative."]
    if int(config.deposit_per_cover) > 0 and config.booking_max_days_ahead > DEPOSIT_HOLD_MAX_DAYS:
        problems["booking_max_days_ahead"] = [
            f"Deposit holds last about {DEPOSIT_HOLD_MAX_DAYS} days, so with deposits "
            f"guests can book at most {DEPOSIT_HOLD_MAX_DAYS} days ahead."
        ]
    if (config.qr_ordering_enabled or config.qr_payment_enabled) and not config.public_slug:
        problems["public_slug"] = ["Pick a public address before turning guest ordering on."]
    if problems:
        raise errors.ValidationError(fields=problems)
    config.save()
    audit.record(
        organization_id=location.organization_id,
        location_id=location.id,
        actor_id=getattr(actor, "pk", None),
        action="public.settings_changed",
        object_type="public_settings",
        object_id=str(config.id),
        before=before,
        after=_settings_view(config),
    )
    return config


@transaction.atomic
def rotate_qr_tokens(*, location: Any, actor: Any) -> PublicSettings:
    """Invalidate every printed table QR code at the location (lost, leaked or reprinted)."""
    config = PublicSettings.objects.select_for_update().get(pk=settings_for(location).pk)
    config.qr_token_version += 1
    config.save(update_fields=["qr_token_version", "updated_at"])
    audit.record(
        organization_id=location.organization_id,
        location_id=location.id,
        actor_id=getattr(actor, "pk", None),
        action="public.qr_rotated",
        object_type="public_settings",
        object_id=str(config.id),
        after={"qr_token_version": config.qr_token_version},
    )
    return config


def table_qr_token(*, location: Any, table: Any) -> str:
    config = settings_for(location)
    return tokens.issue_table_token(
        location_id=location.id,
        table_id=table.id,
        version=config.qr_token_version,
        expires_at=timezone.now() + timedelta(days=QR_TOKEN_DAYS),
    )


# =================================================================================================
# Online booking (FOH-05)
# =================================================================================================


@dataclass
class BookingResult:
    reservation: Any
    token: str
    deposit: dict[str, Any] | None
    config: PublicSettings


def booking_config(slug: str) -> PublicSettings:
    config = selectors.settings_by_slug(slug)
    if not config.booking_enabled:
        raise errors.NotFound("Online booking is not available here.", code="booking_disabled")
    return config


def _manage_url(token: str) -> str:
    return f"{django_settings.ORION_FRONTEND_URL}/book/manage/{token}"


def _local(config: PublicSettings, at: datetime) -> str:
    from zoneinfo import ZoneInfo

    return at.astimezone(ZoneInfo(config.location.timezone)).strftime("%a %b %-d at %-I:%M %p")


def _message(reservation: Any, kind: str, subject: str, body: str) -> None:
    """Text and email the guest on record (whichever channels they gave)."""
    guest = reservation.guest
    key = f"{kind}:{reservation.id}:{reservation.starts_at.isoformat()}:{reservation.party_size}"
    common = {
        "organization_id": reservation.organization_id,
        "location_id": reservation.location_id,
        "kind": kind,
        "body": body,
    }
    if guest.phone:
        notifications.send_sms(to=guest.phone, dedupe_key=f"{key}:sms", **common)
    if guest.email:
        notifications.send_email(
            to=guest.email, subject=subject, dedupe_key=f"{key}:email", **common
        )


def _expiry(reservation: Any) -> datetime:
    expires: datetime = reservation.starts_at + timedelta(days=1)
    return expires


def _token_for(reservation: Any) -> str:
    return tokens.issue_booking_token(
        location_id=reservation.location_id,
        reservation_id=reservation.id,
        expires_at=_expiry(reservation),
    )


def _send_confirmation(
    reservation: Any, config: PublicSettings, hold: DepositHold | None = None
) -> None:
    location = config.location
    lines = [
        f"{location.name}: you're booked for {reservation.party_size} on "
        f"{_local(config, reservation.starts_at)}.",
        f"Change or cancel: {_manage_url(_token_for(reservation))}",
    ]
    if hold is not None:
        lines.append(f"A card hold of {_money(hold.amount, location.currency)} is in place.")
    if config.cancellation_policy:
        lines.append(config.cancellation_policy)
    _message(
        reservation, "booking.confirmation", f"Your booking at {location.name}", "\n".join(lines)
    )
    floor_services.mark_confirmation_sent(reservation=reservation)


def _money(amount: int, currency: str) -> str:
    symbol = {"USD": "$", "NPR": "Rs "}.get(currency, f"{currency} ")
    return f"{symbol}{int(amount) // 100}.{int(amount) % 100:02d}"


def _clean_contact(data: dict[str, Any]) -> dict[str, str]:
    name = str(data.get("name", "")).strip()[:120]
    phone = str(data.get("phone", "")).strip()[:20]
    email = str(data.get("email", "")).strip()[:254]
    problems: dict[str, list[str]] = {}
    if not name:
        problems["name"] = ["Enter your name."]
    if not phone and not email:
        problems["phone"] = ["Give a phone number or an email so we can confirm your booking."]
    if problems:
        raise errors.ValidationError(fields=problems)
    return {"name": name, "phone": phone, "email": email}


def _validate_request(
    config: PublicSettings, starts_at: datetime, party_size: int, now: datetime
) -> None:
    if party_size < 1:
        raise errors.ValidationError(fields={"party_size": ["At least one guest."]})
    if party_size > config.booking_party_size_max:
        raise errors.BusinessRuleViolation(
            f"For parties over {config.booking_party_size_max}, please call "
            f"{config.location.phone or 'the restaurant'}.",
            code="party_too_large",
        )
    if not selectors.is_bookable_start(config, starts_at, now):
        raise errors.BusinessRuleViolation(
            "That time is not available for online booking.", code="slot_unavailable"
        )


def _reserve_table(
    config: PublicSettings,
    *,
    starts_at: datetime,
    party_size: int,
    contact: dict[str, str],
    notes: str,
    occasion: str,
    exclude: Any = None,
) -> Any:
    """Create the reservation on the first free table. Another booking can win a table between
    our look and our write (the database refuses overlaps), so try the next one."""
    location = config.location
    for table in selectors.free_tables(config, starts_at, party_size):
        try:
            with transaction.atomic():
                return floor_services.create_reservation(
                    location=location,
                    data={
                        "party_size": party_size,
                        "starts_at": starts_at,
                        "guest_name": contact["name"],
                        "guest_phone": contact["phone"],
                        "guest_email": contact["email"],
                        "notes": notes,
                        "occasion": occasion,
                        "source": "online",
                        "table_ids": [table.id],
                    },
                    notify=False,
                )
        except errors.Conflict as exc:
            if exc.code != "table_double_booked":
                raise
        except errors.BusinessRuleViolation as exc:
            if exc.code in ("slot_full", "not_reservable", "too_small"):
                raise errors.BusinessRuleViolation(
                    "That time was just taken. Pick another.", code="slot_unavailable"
                ) from None
            raise
    raise errors.BusinessRuleViolation(
        "That time was just taken. Pick another.", code="slot_unavailable"
    )


def book(*, slug: str, data: dict[str, Any], remote_ip: str = "") -> BookingResult:
    config = booking_config(slug)
    if config.require_captcha and not registry.captcha().verify(
        token=str(data.get("captcha_token", "")), remote_ip=remote_ip
    ):
        raise errors.PermissionDenied(
            "We could not verify you are human. Try again.", code="captcha_failed"
        )
    now = timezone.now()
    starts_at: datetime = data["starts_at"]
    party_size = int(data["party_size"])
    contact = _clean_contact(data)
    _validate_request(config, starts_at, party_size, now)
    reservation = _reserve_table(
        config,
        starts_at=starts_at,
        party_size=party_size,
        contact=contact,
        notes=str(data.get("notes", ""))[:MAX_NOTE],
        occasion=str(data.get("occasion", ""))[:40],
    )
    amount = selectors.deposit_amount(config, starts_at, party_size)
    deposit: dict[str, Any] | None = None
    if amount:
        hold = _start_deposit(config, reservation, amount)
        deposit = deposit_view(config, hold, client_secret=_deposit_secret(config, hold))
    else:
        _send_confirmation(reservation, config)
    return BookingResult(
        reservation=reservation, token=_token_for(reservation), deposit=deposit, config=config
    )


def _gateway_metadata(hold: DepositHold) -> dict[str, str]:
    return {
        "kind": "deposit",
        "deposit_id": str(hold.id),
        "reservation_id": str(hold.reservation_id),
        "location_id": str(hold.location_id),
    }


def _start_deposit(config: PublicSettings, reservation: Any, amount: int) -> DepositHold:
    with transaction.atomic():
        hold = DepositHold.objects.create(
            organization_id=reservation.organization_id,
            location=config.location,
            reservation_id=reservation.id,
            amount=amount,
        )
    try:
        intent = registry.payments().create_online_intent(
            amount=amount,
            currency=config.location.currency,
            idempotency_key=str(hold.id),
            metadata=_gateway_metadata(hold),
            manual_capture=True,
        )
    except Exception:
        logger.exception("deposit intent failed", extra={"deposit_id": str(hold.id)})
        _abandon_deposit(hold, reason="Deposit could not be started")
        raise errors.BusinessRuleViolation(
            "Deposits are unavailable right now. Please try again shortly.",
            code="deposit_unavailable",
        ) from None
    with transaction.atomic():
        DepositHold.objects.filter(pk=hold.pk).update(provider_intent_id=intent.id)
    hold.provider_intent_id = intent.id
    return hold


def _deposit_secret(config: PublicSettings, hold: DepositHold) -> str:
    """The Payment Element client secret. Creating with the same idempotency key returns the
    same intent, so this is safe to call again whenever the guest page needs it."""
    if hold.status != DepositStatus.PENDING:
        return ""
    return (
        registry.payments()
        .create_online_intent(
            amount=int(hold.amount),
            currency=config.location.currency,
            idempotency_key=str(hold.id),
            metadata=_gateway_metadata(hold),
            manual_capture=True,
        )
        .client_secret
    )


def _abandon_deposit(hold: DepositHold, *, reason: str) -> None:
    """Give up on an unpaid deposit: free the table and cancel any authorization."""
    with transaction.atomic():
        locked = selectors.lock_deposit(hold.id)
        if locked.status != DepositStatus.PENDING:
            return
        locked.status = DepositStatus.EXPIRED
        locked.settled_at = timezone.now()
        locked.save(update_fields=["status", "settled_at", "updated_at"])
        reservation = floor.get_reservation(locked.location, locked.reservation_id, lock=True)
        if reservation.status in ACTIVE_RESERVATION:
            floor_services.cancel_reservation(reservation=reservation, reason=reason, notify=False)
    if hold.provider_intent_id:
        try:
            registry.payments().cancel_intent(intent_id=hold.provider_intent_id)
        except Exception:
            logger.exception("could not cancel deposit intent", extra={"deposit_id": str(hold.id)})


def deposit_view(
    config: PublicSettings, hold: DepositHold, *, client_secret: str = ""
) -> dict[str, Any]:
    return {
        "status": hold.status,
        "amount": int(hold.amount),
        "currency": config.location.currency,
        "client_secret": client_secret,
        "publishable_key": django_settings.STRIPE_PUBLISHABLE_KEY if client_secret else "",
        "expires_at": hold.created_at + timedelta(minutes=DEPOSIT_PENDING_MINUTES),
    }


# --- Manage links -------------------------------------------------------------------------------


@dataclass
class ManagedBooking:
    config: PublicSettings
    reservation: Any
    hold: DepositHold | None


def _load(token: str, *, lock: bool = False) -> ManagedBooking:
    """The booking a manage token points at. The location comes from the signed claim and the
    reservation is fetched *within* it, so a token can never reach another location's data."""
    claim = tokens.read_booking_token(token)
    location = tenancy.get_location(claim.location_id)
    if location is None:
        raise errors.NotFound()
    config = selectors.settings_for_location(location)
    if config is None:
        raise errors.NotFound()
    reservation = floor.get_reservation(location, claim.reservation_id, lock=lock)
    if reservation.source != "online":
        raise errors.NotFound()  # staff-made bookings have no public manage page
    config.location = location
    hold = selectors.deposit_for_reservation(reservation.id, location)
    return ManagedBooking(config=config, reservation=reservation, hold=hold)


def booking_view(managed: ManagedBooking, *, now: datetime | None = None) -> dict[str, Any]:
    now = now or timezone.now()
    config, reservation, hold = managed.config, managed.reservation, managed.hold
    cutoff = reservation.starts_at - timedelta(hours=config.cancel_cutoff_hours)
    status = reservation.status
    if hold is not None and hold.status == DepositStatus.PENDING and status in HELD_STATUSES:
        status = "pending_deposit"
    changeable = reservation.status in HELD_STATUSES and now <= cutoff
    return {
        "id": reservation.id,
        "status": status,
        "starts_at": reservation.starts_at,
        "party_size": reservation.party_size,
        "duration_minutes": reservation.duration_minutes,
        "occasion": reservation.occasion,
        "notes": reservation.notes,
        "location": {
            "name": config.location.name,
            "address": config.location.address,
            "phone": config.location.phone,
            "timezone": config.location.timezone,
        },
        "cancellation_policy": config.cancellation_policy,
        "free_change_until": cutoff,
        "can_change": changeable,
        "can_cancel": reservation.status in HELD_STATUSES,
        "deposit": (
            {
                "status": hold.status,
                "amount": int(hold.amount),
                "currency": config.location.currency,
                "client_secret": "",
                "publishable_key": "",
                "expires_at": hold.created_at + timedelta(minutes=DEPOSIT_PENDING_MINUTES),
            }
            if hold is not None
            else None
        ),
    }


def get_booking(*, token: str) -> dict[str, Any]:
    return booking_view(_load(token))


def deposit_session(*, token: str) -> dict[str, Any]:
    """A fresh Payment Element secret for a booking still waiting on its deposit."""
    managed = _load(token)
    if managed.hold is None or managed.hold.status != DepositStatus.PENDING:
        raise errors.InvalidTransition("There is no deposit to pay.", code="no_deposit_due")
    if managed.reservation.status not in HELD_STATUSES:
        raise errors.InvalidTransition("This booking was canceled.", code="booking_canceled")
    return deposit_view(
        managed.config, managed.hold, client_secret=_deposit_secret(managed.config, managed.hold)
    )


def confirm_deposit(*, token: str) -> dict[str, Any]:
    """After the guest's card is confirmed in the Payment Element, secure the booking."""
    managed = _load(token)
    hold = managed.hold
    if hold is None:
        raise errors.InvalidTransition("There is no deposit to confirm.", code="no_deposit_due")
    if hold.status == DepositStatus.EXPIRED or managed.reservation.status not in ACTIVE_RESERVATION:
        raise errors.Conflict(
            "The time to complete the deposit ran out and the table was released.",
            code="deposit_expired",
        )
    if hold.status == DepositStatus.PENDING:
        _try_secure_deposit(managed)
        managed = _load(token)
        if managed.hold is not None and managed.hold.status == DepositStatus.PENDING:
            raise errors.Conflict(
                "Your card has not been confirmed yet.", code="deposit_incomplete"
            )
    return booking_view(managed)


def _try_secure_deposit(managed: ManagedBooking) -> bool:
    hold = managed.hold
    assert hold is not None  # noqa: S101 (callers check)
    if not hold.provider_intent_id:
        return False
    try:
        intent = registry.payments().retrieve_intent(intent_id=hold.provider_intent_id)
    except Exception:
        logger.exception("deposit lookup failed", extra={"deposit_id": str(hold.id)})
        raise errors.BusinessRuleViolation(
            "We could not confirm your card yet. Try again in a moment.",
            code="gateway_unavailable",
        ) from None
    if intent.status not in ("requires_capture", "succeeded"):
        if intent.failure_code:
            raise errors.BusinessRuleViolation(
                intent.failure_message or "Your card was declined.", code="deposit_declined"
            )
        return False
    with transaction.atomic():
        locked = selectors.lock_deposit(hold.id)
        if locked.status != DepositStatus.PENDING:
            return locked.status == DepositStatus.HELD
        locked.status = DepositStatus.HELD
        locked.card_brand = intent.card_brand[:16]
        locked.card_last4 = intent.card_last4[:4]
        locked.save(update_fields=["status", "card_brand", "card_last4", "updated_at"])
    _send_confirmation(managed.reservation, managed.config, locked)
    return True


def cancel_booking(*, token: str) -> dict[str, Any]:
    """Cancel from the manage link. Repeating it is harmless. A deposit is released when the
    guest cancels in time and kept when they cancel inside the policy window."""
    managed = _load(token)
    reservation, hold, config = managed.reservation, managed.hold, managed.config
    if reservation.status == "canceled":
        return booking_view(managed)
    if reservation.status not in HELD_STATUSES:
        raise errors.InvalidTransition(
            "This booking can no longer be canceled online. Please call the restaurant.",
            code="booking_not_cancelable",
        )
    now = timezone.now()
    forfeits = now > reservation.starts_at - timedelta(hours=config.cancel_cutoff_hours)
    outcome = ""
    if hold is not None and hold.status == DepositStatus.HELD:
        _settle(hold.id, capture=forfeits)
        outcome = (
            f"Your deposit of {_money(hold.amount, config.location.currency)} was charged under "
            "the cancellation policy."
            if forfeits
            else "Your card hold was released."
        )
    elif hold is not None and hold.status == DepositStatus.PENDING:
        _abandon_deposit(hold, reason="Canceled by guest")
    with transaction.atomic():
        locked = floor.get_reservation(config.location, reservation.id, lock=True)
        if locked.status in HELD_STATUSES:
            floor_services.cancel_reservation(
                reservation=locked, reason="Canceled by guest online", notify=False
            )
    _message(
        reservation,
        "booking.canceled",
        f"Your booking at {config.location.name} is canceled",
        " ".join(
            x
            for x in (
                f"{config.location.name}: your booking for {_local(config, reservation.starts_at)} "
                "is canceled.",
                outcome,
            )
            if x
        ),
    )
    return booking_view(_load(token))


def modify_booking(*, token: str, data: dict[str, Any]) -> BookingResult:
    """Move a booking or change its party size, under the same rules as a new booking. Changes
    close at the cancellation cutoff, and a booking with a deposit cannot change the amount."""
    managed = _load(token)
    reservation, hold, config = managed.reservation, managed.hold, managed.config
    now = timezone.now()
    if reservation.status not in HELD_STATUSES:
        raise errors.InvalidTransition(
            "This booking can no longer be changed online.", code="booking_not_changeable"
        )
    if now > reservation.starts_at - timedelta(hours=config.cancel_cutoff_hours):
        raise errors.BusinessRuleViolation(
            f"Bookings can be changed online until {config.cancel_cutoff_hours} hours before. "
            f"Please call {config.location.phone or 'the restaurant'}.",
            code="too_late_to_change",
        )
    if hold is not None and hold.status in (DepositStatus.EXPIRED, DepositStatus.RELEASED):
        raise errors.InvalidTransition("This booking was canceled.", code="booking_canceled")
    starts_at: datetime = data.get("starts_at") or reservation.starts_at
    party_size = int(data.get("party_size") or reservation.party_size)
    if starts_at == reservation.starts_at and party_size == reservation.party_size:
        return BookingResult(
            reservation=reservation,
            token=token,
            deposit=booking_view(managed)["deposit"],
            config=config,
        )
    _validate_request(config, starts_at, party_size, now)
    new_deposit = selectors.deposit_amount(config, starts_at, party_size)
    old_deposit = int(hold.amount) if hold is not None else 0
    if new_deposit != old_deposit:
        raise errors.BusinessRuleViolation(
            "This change would alter your deposit. Please cancel and book again, or call us.",
            code="deposit_would_change",
        )
    duration = floor_services.duration_for(floor_services.settings_for(config.location), party_size)
    own_tables = [h.table_id for h in reservation.holds.filter(active=True)]
    candidates = [
        t.id for t in floor.available_tables(config.location, starts_at, duration, party_size)
    ]
    for table_id in dict.fromkeys([*own_tables, *candidates]):
        try:
            with transaction.atomic():
                locked = floor.get_reservation(config.location, reservation.id, lock=True)
                updated = floor_services.update_reservation(
                    reservation=locked,
                    notify=False,
                    data={
                        "starts_at": starts_at,
                        "party_size": party_size,
                        "duration_minutes": duration,
                        "table_ids": [table_id],
                    },
                )
            break
        except errors.Conflict as exc:
            if exc.code != "table_double_booked":
                raise
        except errors.BusinessRuleViolation as exc:
            if exc.code == "slot_full":
                raise errors.BusinessRuleViolation(
                    "That time is full. Pick another.", code="slot_unavailable"
                ) from None
            if exc.code not in ("too_small", "not_reservable"):
                raise
    else:
        raise errors.BusinessRuleViolation(
            "That time is not available. Pick another.", code="slot_unavailable"
        )
    fresh = ManagedBooking(
        config=config, reservation=floor.get_reservation(config.location, updated.id), hold=hold
    )
    new_token = _token_for(fresh.reservation)
    _message(
        fresh.reservation,
        "booking.changed",
        f"Your booking at {config.location.name} changed",
        f"{config.location.name}: your booking is now {_local(config, starts_at)} for "
        f"{party_size}. Change or cancel: {_manage_url(new_token)}",
    )
    return BookingResult(
        reservation=fresh.reservation,
        token=new_token,
        deposit=booking_view(fresh)["deposit"],
        config=config,
    )


# --- Deposit settlement -------------------------------------------------------------------------


def _settle(hold_id: UUID, *, capture: bool) -> DepositHold:
    """Capture (keep) or release a held deposit. Safe to repeat: gateway calls carry fixed
    idempotency keys and the row only moves out of ``held`` once."""
    hold = DepositHold.objects.select_related("location").get(pk=hold_id)
    if hold.status != DepositStatus.HELD:
        return hold
    gateway = registry.payments()
    try:
        if capture:
            result = gateway.capture_intent(
                intent_id=hold.provider_intent_id,
                amount=int(hold.amount),
                idempotency_key=f"capture-{hold.id}",
            )
            if result.status != "succeeded":
                raise RuntimeError(f"capture returned {result.status}")
        else:
            gateway.cancel_intent(intent_id=hold.provider_intent_id)
    except Exception:
        logger.exception("deposit settlement failed", extra={"deposit_id": str(hold.id)})
        raise errors.BusinessRuleViolation(
            "We could not settle your deposit just now. Please try again.",
            code="gateway_unavailable",
        ) from None
    with transaction.atomic():
        locked = selectors.lock_deposit(hold.id)
        if locked.status == DepositStatus.HELD:
            locked.status = DepositStatus.CAPTURED if capture else DepositStatus.RELEASED
            locked.settled_at = timezone.now()
            locked.save(update_fields=["status", "settled_at", "updated_at"])
    return locked


def settle_deposit_for_status(*, reservation_id: UUID, location_id: UUID, status: str) -> None:
    """Event handler body: a no-show keeps the deposit; arriving, being seated, completing or
    a staff cancellation release it (the guest then pays the full check)."""
    if status not in (
        "no_show",
        "arrived",
        "seated",
        "completed",
        "canceled",
    ):
        return
    hold = DepositHold.objects.filter(
        reservation_id=reservation_id, location_id=location_id, status=DepositStatus.HELD
    ).first()
    if hold is None:
        return
    try:
        _settle(hold.id, capture=status == "no_show")
    except errors.DomainError:
        logger.warning("deposit left held after %s", status, extra={"deposit_id": str(hold.id)})


def expire_unconfirmed_deposits(*, now: datetime | None = None) -> int:
    """Release tables whose deposit was never completed (beat task). A card that was in fact
    authorized but never confirmed by the guest page is secured instead of thrown away."""
    now = now or timezone.now()
    cutoff = now - timedelta(minutes=DEPOSIT_PENDING_MINUTES)
    released = 0
    for hold in selectors.stale_pending_deposits(cutoff):
        config = selectors.settings_for_location(hold.location)
        if hold.provider_intent_id and config is not None:
            config.location = hold.location
            reservation = floor.get_reservation(hold.location, hold.reservation_id)
            try:
                if _try_secure_deposit(
                    ManagedBooking(config=config, reservation=reservation, hold=hold)
                ):
                    continue
            except errors.DomainError:
                pass
        _abandon_deposit(hold, reason="Deposit not completed in time")
        released += 1
    return released


# =================================================================================================
# QR table ordering and pay (FOH-06)
# =================================================================================================


@dataclass
class TableContext:
    config: PublicSettings
    location: Any
    table: Any


def resolve_table(token: str) -> TableContext:
    """Verify a table QR token and load its table *within the location the token names*."""
    claim = tokens.read_table_token(token)
    location = tenancy.get_location(claim.location_id)
    if location is None:
        raise errors.NotFound()
    config = selectors.settings_for_location(location)
    if config is None or claim.version != config.qr_token_version:
        raise errors.NotFound("This QR code is no longer valid.", code="link_expired")
    if not (config.qr_ordering_enabled or config.qr_payment_enabled):
        raise errors.NotFound("Table ordering is not available here.", code="qr_disabled")
    table = floor.get_table(location, claim.table_id)
    return TableContext(config=config, location=location, table=table)


def _require(flag: bool, what: str) -> None:
    if not flag:
        raise errors.NotFound(f"{what} is not available at this table.", code="qr_disabled")


def table_info(*, token: str) -> dict[str, Any]:
    ctx = resolve_table(token)
    seating = floor.seating_for_table(ctx.location, ctx.table.id)
    check = _open_check(ctx, seating)
    return {
        "location_name": ctx.location.name,
        "table_name": ctx.table.name,
        "currency": ctx.location.currency,
        "ordering_enabled": ctx.config.qr_ordering_enabled,
        "payment_enabled": ctx.config.qr_payment_enabled,
        "auto_send": ctx.config.qr_auto_send,
        "seated": seating is not None,
        "has_check": check is not None,
    }


def table_menu(*, token: str, exclude_allergens: set[str], dietary: set[str]) -> dict[str, Any]:
    ctx = resolve_table(token)
    return {
        "location_name": ctx.location.name,
        **selectors.public_menu(
            ctx.location,
            at=timezone.now(),
            exclude_allergens=exclude_allergens,
            dietary=dietary,
        ),
    }


def _open_check(ctx: TableContext, seating: Any) -> Any:
    if seating is None:
        return None
    return orders_selectors.open_checks(ctx.location, seating_id=seating.id).first()


def _clean_lines(ctx: TableContext, lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not lines:
        raise errors.ValidationError(fields={"items": ["Add at least one item."]})
    if len(lines) > MAX_CART_LINES:
        raise errors.ValidationError(
            fields={"items": [f"At most {MAX_CART_LINES} different items per order."]}
        )
    orderable = selectors.orderable_item_ids(ctx.location, at=timezone.now())
    cleaned: list[dict[str, Any]] = []
    for line in lines:
        if line["item_id"] not in orderable:
            raise errors.ValidationError(
                "One of those items is not on the menu right now.",
                code="item_unavailable",
                fields={"items": [str(line["item_id"])]},
            )
        quantity = int(line.get("quantity", 1))
        if not 1 <= quantity <= MAX_LINE_QUANTITY:
            raise errors.ValidationError(
                fields={"quantity": [f"Between 1 and {MAX_LINE_QUANTITY}."]}
            )
        cleaned.append(
            {
                "id": uuid7(),
                "item_id": line["item_id"],
                "quantity": quantity,
                "modifiers": list(line.get("modifiers") or []),
                "notes": str(line.get("notes") or "")[:200],
                "allergy": str(line.get("allergy") or "")[:200],
            }
        )
    return cleaned


def place_guest_order(
    *, token: str, client_id: UUID, lines: list[dict[str, Any]], note: str = ""
) -> GuestOrder:
    """Add the guest's cart to the table's check (source ``guest``). Replaying ``client_id``
    returns the first result and adds nothing."""
    ctx = resolve_table(token)
    _require(ctx.config.qr_ordering_enabled, "Ordering")
    existing = selectors.guest_order_by_client_id(ctx.location, client_id)
    if existing is not None:
        if existing.table_id != ctx.table.id:
            raise errors.Conflict("That order id is already used.", code="id_conflict")
        return existing
    cleaned = _clean_lines(ctx, lines)
    with transaction.atomic():
        seating = floor.seating_for_table(ctx.location, ctx.table.id)
        if seating is None:
            raise errors.Conflict(
                "Your table is not open yet. Please ask a member of staff.", code="table_not_ready"
            )
        seating = floor.get_seating(ctx.location, seating.id, lock=True)  # one opener at a time
        replay = selectors.guest_order_by_client_id(ctx.location, client_id)
        if replay is not None:  # a concurrent identical request won the race
            if replay.table_id != ctx.table.id:
                raise errors.Conflict("That order id is already used.", code="id_conflict")
            return replay
        check = _open_check(ctx, seating)
        if check is None:
            if seating.server is None:
                raise errors.Conflict(
                    "Your server will be right with you to open your tab.", code="table_not_ready"
                )
            check = orders.open_check(
                location=ctx.location, actor=seating.server, seating_id=seating.id
            )
        orders.add_items(check=check, items=cleaned, actor=None, source="guest")
        ids = [str(line["id"]) for line in cleaned]
        order = GuestOrder.objects.create(
            organization_id=ctx.location.organization_id,
            location=ctx.location,
            table=ctx.table,
            client_id=client_id,
            check_id=check.id,
            item_ids=ids,
            note=note[:200],
        )
        if ctx.config.qr_auto_send:
            orders.send_items(check=check, actor=None, item_ids=[UUID(i) for i in ids])
            order.status = GuestOrderStatus.SENT
            order.decided_at = timezone.now()
            order.save(update_fields=["status", "decided_at", "updated_at"])
        else:
            _tell_staff(ctx, check, order)
    return order


def _tell_staff(ctx: TableContext, check: Any, order: GuestOrder) -> None:
    from apps.core import realtime

    realtime.broadcast(
        ctx.location.id,
        "pos",
        "guest_order.pending",
        {"guest_order_id": str(order.id), "check_id": str(check.id), "table": ctx.table.name},
    )
    notifications.notify(
        organization_id=ctx.location.organization_id,
        location_id=ctx.location.id,
        user_id=check.server_id,
        kind="guest_order.pending",
        title=f"Table {ctx.table.name}: guest order waiting",
        body="Confirm to send it to the kitchen.",
    )


def guest_order_status(*, token: str, client_id: UUID) -> GuestOrder:
    ctx = resolve_table(token)
    order = selectors.guest_order_by_client_id(ctx.location, client_id)
    if order is None or order.table_id != ctx.table.id:
        raise errors.NotFound()
    return order


@transaction.atomic
def confirm_guest_order(*, location: Any, order_id: UUID | str, actor: Any) -> GuestOrder:
    order = selectors.get_guest_order(location, order_id, lock=True)
    if order.status == GuestOrderStatus.SENT:
        return order  # replay
    if order.status != GuestOrderStatus.PENDING:
        raise errors.InvalidTransition("This order was already declined.")
    check = orders_selectors.get_check(location, order.check_id, lock=True)
    wanted = [UUID(i) for i in order.item_ids]
    live = [
        i.id
        for i in orders_selectors.items_by_ids(location, wanted)
        if i.status in ("unsent", "held")
    ]
    if live:
        orders.send_items(check=check, actor=actor, item_ids=live)
    order.status = GuestOrderStatus.SENT
    order.decided_at = timezone.now()
    order.decided_by = actor
    order.save(update_fields=["status", "decided_at", "decided_by", "updated_at"])
    return order


@transaction.atomic
def reject_guest_order(*, location: Any, order_id: UUID | str, actor: Any) -> GuestOrder:
    order = selectors.get_guest_order(location, order_id, lock=True)
    if order.status == GuestOrderStatus.REJECTED:
        return order
    if order.status != GuestOrderStatus.PENDING:
        raise errors.InvalidTransition("This order was already sent to the kitchen.")
    items = orders_selectors.items_by_ids(location, [UUID(i) for i in order.item_ids])
    if any(i.status not in ("unsent", "held", "removed") for i in items):
        raise errors.InvalidTransition(
            "Some of these items were already sent. Void them from the check instead."
        )
    for item in items:
        orders.void_item(item=item, actor=actor, reason="Guest order declined")
    order.status = GuestOrderStatus.REJECTED
    order.decided_at = timezone.now()
    order.decided_by = actor
    order.save(update_fields=["status", "decided_at", "decided_by", "updated_at"])
    return order


# --- The table's check and paying it --------------------------------------------------------------


def _check_body(ctx: TableContext, check: Any) -> dict[str, Any]:
    pending = payment_selectors.pending_amount(ctx.location, check.id)
    items = [
        {
            "id": i.id,
            "name": i.name,
            "quantity": i.quantity,
            "modifiers": [m["name"] for m in i.modifiers],
            "status": i.status,
            "origin": i.source,
            "line_total": int(i.line_total),
        }
        for i in check.items.all()
        if i.status in ("unsent", "held", "sent")
    ]
    return {
        "id": check.id,
        "number": check.number,
        "items": items,
        "subtotal": int(check.subtotal),
        "discount_total": int(check.discount_total),
        "service_charge_total": int(check.service_charge_total),
        "tax_total": int(check.tax_total),
        "total": int(check.total),
        "paid_total": int(check.paid_total),
        "balance_due": check.balance_due,
        "payable_now": max(check.balance_due - pending, 0),
        "tip_options": [
            {"percent_bp": t.percent_bp, "amount": t.amount}
            for t in payment_selectors.tip_options(ctx.location, check)
        ],
        "awaiting_confirmation": selectors.check_has_pending_guest_order(ctx.location, check.id),
    }


def table_check(*, token: str) -> dict[str, Any]:
    ctx = resolve_table(token)
    seating = floor.seating_for_table(ctx.location, ctx.table.id)
    check = _open_check(ctx, seating)
    return {
        "currency": ctx.location.currency,
        "check": _check_body(ctx, check) if check is not None else None,
    }


def _payable_check(ctx: TableContext) -> Any:
    _require(ctx.config.qr_payment_enabled, "Paying")
    seating = floor.seating_for_table(ctx.location, ctx.table.id)
    check = _open_check(ctx, seating)
    if check is None:
        raise errors.Conflict("There is nothing to pay at this table.", code="no_check")
    if selectors.check_has_pending_guest_order(ctx.location, check.id):
        raise errors.Conflict(
            "Your order is waiting for your server to confirm. You can pay once it is sent.",
            code="orders_unconfirmed",
        )
    return check


def start_guest_payment(
    *,
    token: str,
    client_id: UUID,
    amount: int | None = None,
    ways: int | None = None,
    tip: int = 0,
) -> dict[str, Any]:
    """Begin paying the whole balance, a custom amount, or one even share. Returns what the
    Payment Element needs. The server decides what is payable; the client only asks."""
    ctx = resolve_table(token)
    check = _payable_check(ctx)
    check = orders_selectors.get_check(ctx.location, check.id)
    payable = max(check.balance_due - payment_selectors.pending_amount(ctx.location, check.id), 0)
    existing = payments_replay(ctx, client_id)
    if existing is None:
        if payable <= 0:
            raise errors.Conflict("This check is already paid.", code="nothing_due")
        if amount is not None and ways is not None:
            raise errors.ValidationError(fields={"amount": ["Choose an amount or a share."]})
        if ways is not None:
            share = payment_selectors.split(ctx.location, check.id, by="even", ways=ways)[0]
            amount = share.amount
        if amount is None:
            amount = payable
        if not 1 <= amount <= payable:
            raise errors.BusinessRuleViolation(
                "That is more than what is still due.",
                code="overpayment",
                fields={"payable_now": [str(payable)]},
            )
        if not 0 <= tip <= max(int(check.subtotal), 0):
            raise errors.ValidationError(fields={"tip": ["That tip is not allowed."]})
    payment, secret = payments.start_online_card_payment(
        location=ctx.location,
        check_id=check.id,
        amount=int(existing.amount) if existing else int(amount or 0),
        tip=int(existing.tip) if existing else tip,
        client_id=client_id,
    )
    if payment.status == "failed":
        raise errors.BusinessRuleViolation(
            payment.failure_message or "Payment is unavailable.", code="payment_unavailable"
        )
    return {
        "payment_id": payment.id,
        "status": payment.status,
        "amount": int(payment.amount),
        "tip": int(payment.tip),
        "currency": ctx.location.currency,
        "client_secret": secret,
        "publishable_key": django_settings.STRIPE_PUBLISHABLE_KEY if secret else "",
    }


def payments_replay(ctx: TableContext, client_id: UUID) -> Any:
    """A payment this device already started at this table, or None. A client id that belongs
    to another location's or table's payment is refused, never returned."""
    found = payment_selectors.payment_by_client_id(ctx.location, client_id)
    if found is None:
        return None
    check = _open_check(ctx, floor.seating_for_table(ctx.location, ctx.table.id))
    if check is None or found.check_ref_id != check.id:
        raise errors.Conflict("That payment id is already used.", code="id_conflict")
    return found


def confirm_guest_payment(*, token: str, payment_id: UUID) -> dict[str, Any]:
    ctx = resolve_table(token)
    _require(ctx.config.qr_payment_enabled, "Paying")
    payment = payment_selectors.get_payment(ctx.location, payment_id)
    seating = floor.seating_for_table(ctx.location, ctx.table.id)
    check = _open_check(ctx, seating)
    if check is None or payment.check_ref_id != check.id:
        # Paid in full and closed since? Allow the receipt for a closed check at this table.
        closed = orders_selectors.checks(ctx.location).filter(pk=payment.check_ref_id).first()
        if closed is None or closed.table_label != ctx.table.name:
            raise errors.NotFound()
    payment = payments.confirm_online_payment(location=ctx.location, payment_id=payment.id)
    closed_now = False
    if payment.status == "succeeded":
        closed_now = _close_if_settled(ctx, payment.check_ref_id)
    return {
        "payment_id": payment.id,
        "status": payment.status,
        "failure_message": payment.failure_message,
        "check_closed": closed_now,
    }


def _close_if_settled(ctx: TableContext, check_id: UUID) -> bool:
    """A fully paid check with nothing left to send closes itself and frees the table state."""
    check = orders_selectors.get_check(ctx.location, check_id)
    if check.status == "closed":
        return True
    if check.balance_due != 0:
        return False
    try:
        orders.close_check(check=check, actor=None)
    except errors.BusinessRuleViolation:
        return False  # unsent items or a refund pending: the server closes it
    return True


def guest_receipt(*, token: str, payment_id: UUID) -> dict[str, Any]:
    """A receipt for one payment made at this table. Server name and card details are left out."""
    ctx = resolve_table(token)
    payment = payment_selectors.get_payment(ctx.location, payment_id)
    check = orders_selectors.checks(ctx.location).filter(pk=payment.check_ref_id).first()
    if check is None or check.table_label != ctx.table.name or payment.status != "succeeded":
        raise errors.NotFound()
    data = receipts.receipt_data(ctx.location, check.id)
    return {
        "location_name": data["location_name"],
        "number": data["number"],
        "table": data["table"],
        "currency": data["currency"],
        "lines": data["lines"],
        "discounts": data["discounts"],
        "subtotal": data["subtotal"],
        "service_charge_total": data["service_charge_total"],
        "tax_total": data["tax_total"],
        "prices_include_tax": data["prices_include_tax"],
        "total": data["total"],
        "paid": int(payment.amount),
        "tip": int(payment.tip),
        "balance_due": data["balance_due"],
        "paid_at": payment.succeeded_at,
    }


def email_guest_receipt(*, token: str, payment_id: UUID, email: str) -> bool:
    ctx = resolve_table(token)
    guest_receipt(token=token, payment_id=payment_id)  # same table/payment checks
    payment = payment_selectors.get_payment(ctx.location, payment_id)
    return payments.email_receipt(
        location=ctx.location, check_id=payment.check_ref_id, email=email.strip().lower()
    )
