"""Floor write side: plan editor, seating and table states, reservations, waitlist (FOH-01..04)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
from django.utils import timezone

from apps.core import errors, realtime
from apps.core.events import publish
from apps.guests import selectors as guest_selectors
from apps.guests import services as guests
from apps.notifications import services as notifications

from . import selectors
from .events import ReservationChanged, SeatingClosed
from .models import (
    ACTIVE_RESERVATION,
    FloorPlan,
    Reservation,
    ReservationSettings,
    ReservationStatus,
    ReservationTable,
    Seating,
    SeatingStatus,
    Section,
    Table,
    WaitlistEntry,
    WaitlistStatus,
)

SLOT_MINUTES = 15


def _changed(location: Any, what: str, **data: Any) -> None:
    realtime.broadcast(location.id, "host", what, data)


# --- Plan editor (FOH-01) ----------------------------------------------------------------------


@transaction.atomic
def save_floor_plan(
    *, location: Any, name: str, sort_order: int = 0, plan: FloorPlan | None = None
) -> FloorPlan:
    plan = plan or FloorPlan(organization_id=location.organization_id, location=location)
    plan.name = name
    plan.sort_order = sort_order
    plan.save()
    _changed(location, "floor.changed")
    return plan


@transaction.atomic
def save_section(
    *, location: Any, name: str, color_index: int = 0, section: Section | None = None
) -> Section:
    section = section or Section(organization_id=location.organization_id, location=location)
    section.name = name
    section.color_index = color_index % 12
    section.save()
    return section


TABLE_FIELDS = (
    "name",
    "shape",
    "zone",
    "seats_min",
    "seats_max",
    "x",
    "y",
    "width",
    "height",
    "rotation",
    "combinable",
    "reservable",
)


@transaction.atomic
def save_layout(*, plan: FloorPlan, tables: list[dict[str, Any]]) -> list[Table]:
    """Replace a plan's tables with the editor's list. Tables left out are archived, so past
    seatings and reservations keep pointing at them."""
    location = plan.location
    existing = {
        t.id: t
        for t in Table.objects.select_for_update().filter(floor_plan=plan, archived_at__isnull=True)
    }
    names: set[str] = set()
    keep: list[Table] = []
    for row in tables:
        name = str(row["name"]).strip()
        if not name:
            raise errors.ValidationError(fields={"tables": ["Every table needs a name."]})
        if name in names:
            raise errors.ValidationError(fields={"tables": [f"Two tables are called {name}."]})
        names.add(name)
        if int(row.get("seats_min", 1)) > int(row.get("seats_max", 4)):
            raise errors.ValidationError(
                fields={"tables": [f"{name}: minimum seats exceed maximum."]}
            )
        table = existing.pop(row["id"], None) if row.get("id") else None
        if row.get("id") and table is None:
            raise errors.NotFound("Table not found on this plan.")
        table = table or Table(
            organization_id=location.organization_id, location=location, floor_plan=plan
        )
        for key in TABLE_FIELDS:
            if key in row:
                setattr(table, key, row[key])
        sid = row.get("section_id")
        table.section = selectors.get_section(location, sid) if sid else None
        table.save()
        keep.append(table)
    now = timezone.now()
    for table in existing.values():
        if selectors.active_seating_for_table(table) is not None:
            raise errors.BusinessRuleViolation(
                f"{table.name} has guests seated; clear it before removing it."
            )
        table.archived_at = now
        table.save(update_fields=["archived_at", "updated_at"])
    _changed(location, "floor.changed")
    return keep


# --- Seating and table state (FOH-02, POS-02) --------------------------------------------------


def _lock_tables(location: Any, table_ids: Iterable[UUID]) -> list[Table]:
    ids = sorted({UUID(str(t)) for t in table_ids}, key=str)
    if not ids:
        raise errors.ValidationError(fields={"table_ids": ["Choose at least one table."]})
    tables = list(
        Table.objects.select_for_update().filter(
            location=location, pk__in=ids, archived_at__isnull=True
        )
    )
    if len(tables) != len(ids):
        raise errors.NotFound("Table not found.")
    if len(tables) > 1 and not all(t.combinable for t in tables):
        raise errors.BusinessRuleViolation(
            "One of these tables cannot be combined.", code="not_combinable"
        )
    return tables


@transaction.atomic
def seat(
    *,
    location: Any,
    table_ids: list[UUID],
    covers: int,
    reservation_id: UUID | None = None,
    waitlist_entry_id: UUID | None = None,
    guest_id: UUID | None = None,
    server_id: int | None = None,
    notes: str = "",
    actor: Any = None,
) -> Seating:
    if covers < 1:
        raise errors.ValidationError(fields={"covers": ["At least one guest."]})
    tables = _lock_tables(location, table_ids)
    for table in tables:
        if selectors.active_seating_for_table(table) is not None:
            raise errors.Conflict(f"{table.name} is already seated.", code="table_occupied")
    now = timezone.now()
    reservation = entry = None
    if reservation_id:
        reservation = selectors.get_reservation(location, reservation_id, lock=True)
        if reservation.status not in (
            ReservationStatus.BOOKED,
            ReservationStatus.CONFIRMED,
            ReservationStatus.ARRIVED,
        ):
            raise errors.InvalidTransition("This reservation cannot be seated.")
        guest_id = reservation.guest_id
        notes = "\n".join(n for n in (reservation.notes, notes) if n)
    if waitlist_entry_id:
        entry = selectors.get_waitlist_entry(location, waitlist_entry_id, lock=True)
        if entry.status not in (WaitlistStatus.WAITING, WaitlistStatus.NOTIFIED):
            raise errors.InvalidTransition("This party is no longer waiting.")
        guest_id = guest_id or entry.guest_id
    seating = Seating.objects.create(
        organization_id=location.organization_id,
        location=location,
        covers=covers,
        guest_id=guest_id
        if guest_id and guest_selectors.guests(location.organization).filter(pk=guest_id).exists()
        else None,
        reservation=reservation,
        waitlist_entry=entry,
        server_id=server_id,
        seated_at=now,
        notes=notes,
        created_by=actor,
    )
    seating.tables.set(tables)
    for table in tables:
        if table.needs_cleaning:
            table.needs_cleaning = False
            table.save(update_fields=["needs_cleaning", "updated_at"])
    if reservation is not None:
        reservation.status = ReservationStatus.SEATED
        reservation.arrived_at = reservation.arrived_at or now
        reservation.save()
        _move_holds(reservation, tables)
        _reservation_changed(reservation)
    if entry is not None:
        entry.status = WaitlistStatus.SEATED
        entry.seated_at = now
        entry.ended_at = now
        entry.save()
        _changed(location, "waitlist.changed")
    _changed(location, "floor.changed")
    return seating


def _move_holds(reservation: Reservation, tables: list[Table]) -> None:
    """Point a seated reservation's holds at the tables it actually got (if free)."""
    current = {h.table_id for h in reservation.holds.filter(active=True)}
    if current == {t.id for t in tables}:
        return
    reservation.holds.update(active=False)
    period = DateTimeTZRange(timezone.now(), _ends_at(reservation))
    for table in tables:
        try:
            with transaction.atomic():
                ReservationTable.objects.create(
                    organization_id=reservation.organization_id,
                    reservation=reservation,
                    table=table,
                    period=period,
                )
        except IntegrityError:
            # The table is booked later for someone else; the host sees the conflict on the floor.
            continue


@transaction.atomic
def set_seating_status(*, seating_id: UUID, location: Any, status: str) -> Seating:
    """Called by orders as a check progresses: ordered → mains out → check dropped → paid."""
    seating = selectors.get_seating(location, seating_id, lock=True)
    if seating.status == SeatingStatus.CLOSED:
        return seating
    if status not in SeatingStatus.values or status == SeatingStatus.CLOSED:
        raise errors.ValidationError(fields={"status": ["Unknown status."]})
    seating.status = status
    seating.save(update_fields=["status", "updated_at"])
    _changed(location, "floor.changed")
    return seating


@transaction.atomic
def close_seating(*, seating_id: UUID, location: Any, spend: int = 0) -> Seating:
    """The party left: tables need cleaning, the reservation completes, the guest gets a visit."""
    seating = selectors.get_seating(location, seating_id, lock=True)
    if seating.status == SeatingStatus.CLOSED:
        return seating
    now = timezone.now()
    seating.status = SeatingStatus.CLOSED
    seating.ended_at = now
    seating.save(update_fields=["status", "ended_at", "updated_at"])
    seating.tables.update(needs_cleaning=True)
    if seating.reservation_id:
        reservation = Reservation.objects.select_for_update().get(pk=seating.reservation_id)
        reservation.status = ReservationStatus.COMPLETED
        reservation.save(update_fields=["status", "updated_at"])
        reservation.holds.filter(active=True).update(active=False)
        _reservation_changed(reservation)
    if seating.guest_id:
        guests.record_visit(
            guest_id=seating.guest_id,
            location=location,
            source="reservation" if seating.reservation_id else "walk_in",
            source_id=str(seating.id),
            visited_at=seating.seated_at,
            covers=seating.covers,
            spend=spend,
        )
    publish(
        SeatingClosed(
            organization_id=location.organization_id, location_id=location.id, seating_id=seating.id
        )
    )
    _changed(location, "floor.changed")
    return seating


@transaction.atomic
def mark_table_clean(*, table: Table) -> Table:
    table = Table.objects.select_for_update().get(pk=table.pk)
    table.needs_cleaning = False
    table.save(update_fields=["needs_cleaning", "updated_at"])
    _changed(table.location, "floor.changed")
    return table


@transaction.atomic
def move_seating(*, seating_id: UUID, location: Any, table_ids: list[UUID]) -> Seating:
    seating = selectors.get_seating(location, seating_id, lock=True)
    if seating.status == SeatingStatus.CLOSED:
        raise errors.InvalidTransition("This party has left.")
    tables = _lock_tables(location, table_ids)
    for table in tables:
        other = selectors.active_seating_for_table(table)
        if other is not None and other.id != seating.id:
            raise errors.Conflict(f"{table.name} is already seated.", code="table_occupied")
    seating.tables.set(tables)
    _changed(location, "floor.changed")
    return seating


@transaction.atomic
def merge_seatings(*, location: Any, into_id: UUID, from_id: UUID) -> Seating:
    """POS-02 merge tables: one party now spans both sets of tables."""
    into = selectors.get_seating(location, into_id, lock=True)
    other = selectors.get_seating(location, from_id, lock=True)
    if SeatingStatus.CLOSED in (into.status, other.status) or into.id == other.id:
        raise errors.InvalidTransition("Both tables must be seated.")
    into.tables.add(*other.tables.all())
    into.covers += other.covers
    into.save(update_fields=["covers", "updated_at"])
    other.status = SeatingStatus.CLOSED
    other.ended_at = timezone.now()
    other.save(update_fields=["status", "ended_at", "updated_at"])
    other.tables.clear()
    _changed(location, "floor.changed")
    return into


@transaction.atomic
def set_server(*, seating_id: UUID, location: Any, server_id: int | None) -> Seating:
    """POS-02 transfer a table to another server."""
    seating = selectors.get_seating(location, seating_id, lock=True)
    seating.server_id = server_id
    seating.save(update_fields=["server", "updated_at"])
    _changed(location, "floor.changed")
    return seating


# --- Reservations (FOH-03) ---------------------------------------------------------------------


def settings_for(location: Any) -> ReservationSettings:
    settings, _ = ReservationSettings.objects.get_or_create(
        location=location, defaults={"organization_id": location.organization_id}
    )
    return settings


@transaction.atomic
def update_settings(*, location: Any, data: dict[str, Any]) -> ReservationSettings:
    settings = settings_for(location)
    for key in (
        "max_covers_per_slot",
        "default_duration_minutes",
        "reminder_hours",
        "late_after_minutes",
        "upcoming_window_minutes",
    ):
        if key in data:
            setattr(settings, key, int(data[key]))
    if "durations" in data:
        cleaned = {}
        for size, minutes in dict(data["durations"]).items():
            if int(size) < 1 or not 15 <= int(minutes) <= 600:
                raise errors.ValidationError(
                    fields={"durations": ["Party sizes ≥ 1, 15–600 minutes."]}
                )
            cleaned[str(int(size))] = int(minutes)
        settings.durations = cleaned
    settings.save()
    return settings


def duration_for(settings: ReservationSettings, party_size: int) -> int:
    for size in sorted(int(k) for k in settings.durations):
        if party_size <= size:
            return int(settings.durations[str(size)])
    return settings.default_duration_minutes


def _ends_at(reservation: Reservation) -> datetime:
    return reservation.starts_at + timedelta(minutes=reservation.duration_minutes)


def _slot_start(at: datetime) -> datetime:
    return at.replace(minute=at.minute - at.minute % SLOT_MINUTES, second=0, microsecond=0)


def _check_capacity(
    location: Any,
    settings: ReservationSettings,
    starts_at: datetime,
    party_size: int,
    exclude_id: UUID | None,
) -> None:
    if not selectors.slot_has_capacity(
        location, settings, starts_at, party_size, exclude_id=exclude_id
    ):
        slot = _slot_start(starts_at)
        booked = selectors.covers_in_slot(
            location, slot, slot + timedelta(minutes=SLOT_MINUTES), exclude_id=exclude_id
        )
        raise errors.BusinessRuleViolation(
            f"That time is full ({booked} of {settings.max_covers_per_slot} covers booked). "
            "Try another slot.",
            code="slot_full",
        )


def _hold_tables(reservation: Reservation, table_ids: list[UUID]) -> None:
    reservation.holds.all().delete()
    if not table_ids:
        return
    tables = _lock_tables(reservation.location, table_ids)
    if not all(t.reservable for t in tables):
        raise errors.BusinessRuleViolation(
            "One of these tables is not reservable.", code="not_reservable"
        )
    if sum(t.seats_max for t in tables) < reservation.party_size:
        raise errors.BusinessRuleViolation(
            "These tables do not seat the whole party.", code="too_small"
        )
    period = DateTimeTZRange(reservation.starts_at, _ends_at(reservation))
    for table in tables:
        try:
            with transaction.atomic():
                ReservationTable.objects.create(
                    organization_id=reservation.organization_id,
                    reservation=reservation,
                    table=table,
                    period=period,
                )
        except IntegrityError:
            raise errors.Conflict(
                f"{table.name} is already booked for part of that time.", code="table_double_booked"
            ) from None


def _guest_for(location: Any, data: dict[str, Any], actor: Any) -> Any:
    if data.get("guest_id"):
        return guest_selectors.get_guest(location.organization, data["guest_id"])
    guest = guests.find_or_create(
        organization=location.organization,
        name=data.get("guest_name", ""),
        phone=data.get("guest_phone", ""),
        email=data.get("guest_email", ""),
        actor=actor,
    )
    if guest is None:
        raise errors.ValidationError(fields={"guest_name": ["Enter the guest's name or phone."]})
    return guest


def _reservation_changed(reservation: Reservation) -> None:
    publish(
        ReservationChanged(
            organization_id=reservation.organization_id,
            location_id=reservation.location_id,
            reservation_id=reservation.id,
            status=reservation.status,
        )
    )
    _changed(reservation.location, "reservations.changed")


def _send_guest_message(reservation: Reservation, kind: str, text: str) -> None:
    guest = reservation.guest
    if guest.phone:
        notifications.send_sms(
            organization_id=reservation.organization_id,
            location_id=reservation.location_id,
            to=guest.phone,
            body=text,
            kind=kind,
            dedupe_key=f"{kind}:{reservation.id}:{reservation.starts_at.isoformat()}",
        )
    elif guest.email:
        notifications.send_email(
            organization_id=reservation.organization_id,
            location_id=reservation.location_id,
            to=guest.email,
            subject=f"Your reservation at {reservation.location.name}",
            body=text,
            kind=kind,
            dedupe_key=f"{kind}:{reservation.id}:{reservation.starts_at.isoformat()}",
        )


def _when(reservation: Reservation) -> str:
    from zoneinfo import ZoneInfo

    local = reservation.starts_at.astimezone(ZoneInfo(reservation.location.timezone))
    return local.strftime("%a %b %-d at %-I:%M %p")


@transaction.atomic
def create_reservation(
    *, location: Any, data: dict[str, Any], actor: Any = None, notify: bool = True
) -> Reservation:
    """``notify=False`` skips the standard confirmation (online bookings send their own, with a
    manage link, once any deposit is secured)."""
    party_size = int(data["party_size"])
    if party_size < 1:
        raise errors.ValidationError(fields={"party_size": ["At least one guest."]})
    starts_at: datetime = data["starts_at"]
    if starts_at < timezone.now() - timedelta(hours=1):
        raise errors.ValidationError(fields={"starts_at": ["That time has passed."]})
    settings = settings_for(location)
    _check_capacity(location, settings, starts_at, party_size, None)
    guest = _guest_for(location, data, actor)
    reservation = Reservation.objects.create(
        organization_id=location.organization_id,
        location=location,
        guest=guest,
        party_size=party_size,
        starts_at=starts_at,
        duration_minutes=int(data.get("duration_minutes") or duration_for(settings, party_size)),
        notes=data.get("notes", ""),
        occasion=data.get("occasion", ""),
        tags=list(data.get("tags", [])),
        source=data.get("source", "phone"),
        created_by=actor,
    )
    _hold_tables(reservation, list(data.get("table_ids") or []))
    if notify:
        _send_guest_message(
            reservation,
            "reservation.confirmation",
            f"{location.name}: you're booked for {party_size} on {_when(reservation)}. "
            f"Reply or call {location.phone or 'us'} to change.",
        )
        reservation.confirmation_sent_at = timezone.now()
        reservation.save(update_fields=["confirmation_sent_at", "updated_at"])
    _reservation_changed(reservation)
    return reservation


@transaction.atomic
def update_reservation(
    *, reservation: Reservation, data: dict[str, Any], notify: bool = True
) -> Reservation:
    reservation = Reservation.objects.select_for_update().get(pk=reservation.pk)
    if reservation.status not in (
        ReservationStatus.BOOKED,
        ReservationStatus.CONFIRMED,
        ReservationStatus.ARRIVED,
    ):
        raise errors.InvalidTransition("This reservation can no longer be changed.")
    moved = "starts_at" in data and data["starts_at"] != reservation.starts_at
    for key in ("party_size", "starts_at", "duration_minutes", "notes", "occasion", "tags"):
        if key in data and data[key] is not None:
            setattr(reservation, key, data[key])
    if "party_size" in data or "starts_at" in data:
        _check_capacity(
            reservation.location,
            settings_for(reservation.location),
            reservation.starts_at,
            reservation.party_size,
            reservation.id,
        )
    reservation.save()
    if "table_ids" in data or moved or "duration_minutes" in data:
        table_ids = data.get("table_ids")
        if table_ids is None:
            table_ids = [h.table_id for h in reservation.holds.all()]
        _hold_tables(reservation, list(table_ids))
    if moved and notify:
        _send_guest_message(
            reservation,
            "reservation.changed",
            f"{reservation.location.name}: your booking is now {_when(reservation)} "
            f"for {reservation.party_size}.",
        )
    _reservation_changed(reservation)
    return reservation


@transaction.atomic
def mark_confirmation_sent(*, reservation: Reservation) -> None:
    """For callers that send their own confirmation (online booking)."""
    Reservation.objects.filter(pk=reservation.pk).update(
        confirmation_sent_at=timezone.now(), updated_at=timezone.now()
    )


def _transition(reservation: Reservation, allowed: set[str], to: str) -> Reservation:
    reservation = Reservation.objects.select_for_update().get(pk=reservation.pk)
    if reservation.status not in allowed:
        raise errors.InvalidTransition()
    reservation.status = to
    return reservation


@transaction.atomic
def confirm(*, reservation: Reservation) -> Reservation:
    reservation = _transition(reservation, {ReservationStatus.BOOKED}, ReservationStatus.CONFIRMED)
    reservation.save()
    _reservation_changed(reservation)
    return reservation


@transaction.atomic
def mark_arrived(*, reservation: Reservation) -> Reservation:
    """J-05 check-in. Arriving after the grace period marks the booking late."""
    reservation = _transition(
        reservation,
        {ReservationStatus.BOOKED, ReservationStatus.CONFIRMED},
        ReservationStatus.ARRIVED,
    )
    now = timezone.now()
    reservation.arrived_at = now
    late_after = settings_for(reservation.location).late_after_minutes
    reservation.is_late = now > reservation.starts_at + timedelta(minutes=late_after)
    reservation.save()
    _reservation_changed(reservation)
    return reservation


@transaction.atomic
def cancel_reservation(
    *, reservation: Reservation, reason: str = "", notify: bool = True
) -> Reservation:
    reservation = _transition(
        reservation,
        {ReservationStatus.BOOKED, ReservationStatus.CONFIRMED, ReservationStatus.ARRIVED},
        ReservationStatus.CANCELED,
    )
    reservation.canceled_reason = reason
    reservation.save()
    reservation.holds.update(active=False)
    if notify:
        _send_guest_message(
            reservation,
            "reservation.canceled",
            f"{reservation.location.name}: your booking for {_when(reservation)} is canceled.",
        )
    _reservation_changed(reservation)
    return reservation


@transaction.atomic
def mark_no_show(*, reservation: Reservation) -> Reservation:
    """J-05: no-shows are counted on the guest's record."""
    reservation = _transition(
        reservation,
        {ReservationStatus.BOOKED, ReservationStatus.CONFIRMED},
        ReservationStatus.NO_SHOW,
    )
    if timezone.now() < reservation.starts_at:
        raise errors.BusinessRuleViolation("A booking can only be a no-show after its start time.")
    reservation.save()
    reservation.holds.update(active=False)
    guests.record_no_show(
        guest_id=reservation.guest_id, organization_id=reservation.organization_id
    )
    _reservation_changed(reservation)
    return reservation


def send_due_reminders(*, now: datetime | None = None) -> int:
    """Send one reminder per booking, ``reminder_hours`` before it (beat task, every 15 min)."""
    now = now or timezone.now()
    sent = 0
    for reservation in selectors.reservations_due_reminder(now):
        with transaction.atomic():
            locked = Reservation.objects.select_for_update().get(pk=reservation.pk)
            if locked.reminder_sent_at or locked.status not in ACTIVE_RESERVATION:
                continue
            _send_guest_message(
                locked,
                "reservation.reminder",
                f"Reminder: {locked.location.name}, {_when(locked)}, party of {locked.party_size}. "
                "See you soon!",
            )
            locked.reminder_sent_at = now
            locked.save(update_fields=["reminder_sent_at", "updated_at"])
            sent += 1
    return sent


# --- Waitlist (FOH-04) -------------------------------------------------------------------------


@transaction.atomic
def add_to_waitlist(
    *,
    location: Any,
    name: str,
    party_size: int,
    quoted_minutes: int,
    phone: str = "",
    notes: str = "",
    actor: Any = None,
) -> WaitlistEntry:
    if party_size < 1:
        raise errors.ValidationError(fields={"party_size": ["At least one guest."]})
    phone = guests.normalize_phone(phone)
    guest = guests.find_or_create(
        organization=location.organization, name=name, phone=phone, actor=actor
    )
    entry = WaitlistEntry.objects.create(
        organization_id=location.organization_id,
        location=location,
        guest=guest,
        name=name.strip() or (guest.display_name if guest else ""),
        phone=phone,
        party_size=party_size,
        quoted_minutes=quoted_minutes,
        notes=notes,
        created_by=actor,
    )
    if phone:
        position = selectors.waitlist_position(entry)
        notifications.send_sms(
            organization_id=location.organization_id,
            location_id=location.id,
            to=phone,
            body=(
                f"{location.name}: you're #{position} on the waitlist, about {quoted_minutes} min. "
                "We'll text when your table is ready. Reply C to cancel."
            ),
            kind="waitlist.added",
            dedupe_key=f"waitlist.added:{entry.id}",
        )
    _changed(location, "waitlist.changed")
    return entry


@transaction.atomic
def notify_table_ready(*, entry: WaitlistEntry) -> WaitlistEntry:
    entry = WaitlistEntry.objects.select_for_update().get(pk=entry.pk)
    if entry.status not in (WaitlistStatus.WAITING, WaitlistStatus.NOTIFIED):
        raise errors.InvalidTransition("This party is no longer waiting.")
    entry.status = WaitlistStatus.NOTIFIED
    entry.notified_at = timezone.now()
    entry.save()
    if entry.phone:
        notifications.send_sms(
            organization_id=entry.organization_id,
            location_id=entry.location_id,
            to=entry.phone,
            body=f"{entry.location.name}: your table is ready! Please come to the host stand.",
            kind="waitlist.ready",
            dedupe_key=f"waitlist.ready:{entry.id}:{entry.notified_at.isoformat()}",
        )
    _changed(entry.location, "waitlist.changed")
    return entry


@transaction.atomic
def end_waitlist_entry(*, entry: WaitlistEntry, status: str, source: str = "host") -> WaitlistEntry:
    if status not in (WaitlistStatus.CANCELED, WaitlistStatus.LEFT):
        raise errors.ValidationError(fields={"status": ["Use canceled or left."]})
    entry = WaitlistEntry.objects.select_for_update().get(pk=entry.pk)
    if entry.status not in (WaitlistStatus.WAITING, WaitlistStatus.NOTIFIED):
        raise errors.InvalidTransition("This party is no longer waiting.")
    entry.status = status
    entry.ended_at = timezone.now()
    entry.cancel_source = source
    entry.save()
    _changed(entry.location, "waitlist.changed")
    return entry


def handle_waitlist_reply(from_number: str, body: str) -> bool:
    """FOH-04 two-way SMS: "C" cancels the sender's place in line."""
    if body.strip().upper() not in ("C", "CANCEL"):
        return False
    phone = guests.normalize_phone(from_number)
    entry = selectors.active_waitlist_entry_for_phone(phone)
    if entry is None:
        return False
    with transaction.atomic():
        entry = end_waitlist_entry(entry=entry, status=WaitlistStatus.CANCELED, source="sms")
        notifications.send_sms(
            organization_id=entry.organization_id,
            location_id=entry.location_id,
            to=phone,
            body=(
                f"{entry.location.name}: you've been removed from the waitlist. "
                "Hope to see you soon."
            ),
            kind="waitlist.canceled",
            dedupe_key=f"waitlist.canceled:{entry.id}",
        )
    return True


@transaction.atomic
def archive(*, obj: Any) -> Any:
    obj.archived_at = timezone.now()
    obj.save(update_fields=["archived_at", "updated_at"])
    return obj
