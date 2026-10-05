from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
from django.db.models import Count, Prefetch, Q, QuerySet, Sum

from apps.core.lookups import get_or_404
from apps.core.time import business_day_bounds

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

ACTIVE_WAITLIST = (WaitlistStatus.WAITING, WaitlistStatus.NOTIFIED)


def floor_plans(location: Any) -> QuerySet[FloorPlan]:
    return FloorPlan.objects.filter(location=location, archived_at__isnull=True).order_by(
        "sort_order", "name"
    )


def get_floor_plan(location: Any, plan_id: UUID | str) -> FloorPlan:
    return get_or_404(floor_plans(location), plan_id)


def sections(location: Any) -> QuerySet[Section]:
    return Section.objects.filter(location=location, archived_at__isnull=True).order_by("name")


def get_section(location: Any, section_id: UUID | str) -> Section:
    return get_or_404(sections(location), section_id)


def tables(location: Any) -> QuerySet[Table]:
    return Table.objects.filter(location=location, archived_at__isnull=True).order_by(
        "floor_plan__sort_order", "name"
    )


def get_table(location: Any, table_id: UUID | str) -> Table:
    return get_or_404(tables(location), table_id)


def active_seatings(location: Any) -> QuerySet[Seating]:
    return (
        Seating.objects.filter(location=location)
        .exclude(status=SeatingStatus.CLOSED)
        .select_related("guest", "server", "reservation")
        .prefetch_related("tables")
    )


def active_seating_for_table(table: Table) -> Seating | None:
    return table.seatings.exclude(status=SeatingStatus.CLOSED).first()


def get_seating(location: Any, seating_id: UUID | str, *, lock: bool = False) -> Seating:
    qs = Seating.objects.filter(location=location)
    if lock:
        qs = qs.select_for_update()
    return get_or_404(qs, seating_id)


def seating_for_table(location: Any, table_id: UUID) -> Seating | None:
    return active_seatings(location).filter(tables__id=table_id).first()


def get_reservation(
    location: Any, reservation_id: UUID | str, *, lock: bool = False
) -> Reservation:
    qs = Reservation.objects.filter(location=location).select_related("guest")
    if lock:
        qs = Reservation.objects.filter(location=location).select_for_update()
    return get_or_404(qs, reservation_id)


def reservations_for_day(location: Any, day: date) -> QuerySet[Reservation]:
    start, end = business_day_bounds(location, day)
    return (
        Reservation.objects.filter(location=location, starts_at__gte=start, starts_at__lt=end)
        .select_related("guest")
        .prefetch_related(Prefetch("holds", queryset=ReservationTable.objects.filter(active=True)))
        .order_by("starts_at")
    )


def covers_in_slot(
    location: Any, start: datetime, end: datetime, *, exclude_id: UUID | None = None
) -> int:
    qs = Reservation.objects.filter(
        location=location, status__in=ACTIVE_RESERVATION, starts_at__gte=start, starts_at__lt=end
    )
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)
    return int(qs.aggregate(n=Sum("party_size"))["n"] or 0)


def slot_has_capacity(
    location: Any,
    settings: ReservationSettings,
    starts_at: datetime,
    party_size: int,
    *,
    exclude_id: UUID | None = None,
) -> bool:
    """The location's max-covers-per-15-minutes rule (FOH-03); 0 means no limit."""
    if not settings.max_covers_per_slot:
        return True
    slot = starts_at.replace(
        minute=starts_at.minute - starts_at.minute % 15, second=0, microsecond=0
    )
    booked = covers_in_slot(location, slot, slot + timedelta(minutes=15), exclude_id=exclude_id)
    return booked + party_size <= settings.max_covers_per_slot


def reservations_due_reminder(now: datetime) -> QuerySet[Reservation]:
    """Bookings starting within each location's reminder window that have not been reminded and
    were not made at the last minute (booked at least 2 hours before they start)."""
    candidates = Reservation.objects.filter(
        status__in=ACTIVE_RESERVATION,
        reminder_sent_at__isnull=True,
        starts_at__gt=now,
        starts_at__lte=now + timedelta(hours=72),
    ).select_related("location", "guest")
    ids = []
    settings = {
        s.location_id: s
        for s in ReservationSettings.objects.filter(
            location_id__in=candidates.values("location_id")
        )
    }
    for r in candidates:
        hours = settings[r.location_id].reminder_hours if r.location_id in settings else 24
        if r.starts_at - now <= timedelta(hours=hours) and r.starts_at - r.created_at >= timedelta(
            hours=2
        ):
            ids.append(r.id)
    return Reservation.objects.filter(pk__in=ids)


def available_tables(
    location: Any, starts_at: datetime, duration_minutes: int, party_size: int
) -> list[Table]:
    """Reservable tables not held during the period that seat the party on their own."""
    period = DateTimeTZRange(starts_at, starts_at + timedelta(minutes=duration_minutes))
    held = ReservationTable.objects.filter(
        table__location=location, active=True, period__overlap=period
    ).values_list("table_id", flat=True)
    return list(
        tables(location)
        .filter(reservable=True, seats_max__gte=party_size, seats_min__lte=party_size)
        .exclude(pk__in=list(held))
        .order_by("seats_max", "name")
    )


def get_waitlist_entry(location: Any, entry_id: UUID | str, *, lock: bool = False) -> WaitlistEntry:
    qs = WaitlistEntry.objects.filter(location=location)
    if lock:
        qs = qs.select_for_update()
    return get_or_404(qs, entry_id)


def waitlist(location: Any) -> QuerySet[WaitlistEntry]:
    return WaitlistEntry.objects.filter(location=location, status__in=ACTIVE_WAITLIST).order_by(
        "created_at"
    )


def waitlist_position(entry: WaitlistEntry) -> int:
    return waitlist(entry.location).filter(created_at__lte=entry.created_at).count()


def active_waitlist_entry_for_phone(phone: str) -> WaitlistEntry | None:
    if not phone:
        return None
    return (
        WaitlistEntry.objects.filter(phone=phone, status__in=ACTIVE_WAITLIST)
        .select_related("location")
        .order_by("-created_at")
        .first()
    )


# --- Inputs for HOST intelligence (AI-HOST) ----------------------------------------------------


def finished_seatings(location: Any, *, since: datetime) -> list[tuple[int, datetime, datetime]]:
    """(covers, seated_at, ended_at) of parties that have left, seated since ``since``."""
    return [
        (covers, seated_at, ended_at)
        for covers, seated_at, ended_at in Seating.objects.filter(
            location=location,
            status=SeatingStatus.CLOSED,
            seated_at__gte=since,
            ended_at__isnull=False,
        ).values_list("covers", "seated_at", "ended_at")
        if ended_at is not None
    ]


def guest_section_counts(org: Any, guest_id: UUID | str) -> list[tuple[str, int]]:
    """(section name, parties) for a guest's finished seatings, most frequent first (GST-02)."""
    rows = (
        Seating.objects.filter(organization=org, guest_id=guest_id, status=SeatingStatus.CLOSED)
        .filter(tables__section__isnull=False)
        .values_list("tables__section__name")
        .annotate(parties=Count("id", distinct=True))
        .order_by("-parties", "tables__section__name")
    )
    return [(name, int(n)) for name, n in rows]


def upcoming_holds(location: Any, start: datetime, end: datetime) -> list[ReservationTable]:
    """Active table holds overlapping [start, end) for bookings not yet seated or finished."""
    return list(
        ReservationTable.objects.filter(
            table__location=location,
            active=True,
            period__overlap=DateTimeTZRange(start, end),
            reservation__status__in=[
                ReservationStatus.BOOKED,
                ReservationStatus.CONFIRMED,
                ReservationStatus.ARRIVED,
            ],
        )
        .select_related("reservation")
        .order_by("period")
    )


def reservation_history(
    org: Any, guest_ids: list[UUID], *, before: datetime
) -> dict[UUID, dict[str, int]]:
    """Per guest, how their past reservations (anywhere in the org) ended: counts by status."""
    out: dict[UUID, dict[str, int]] = {}
    rows = (
        Reservation.objects.filter(organization=org, guest_id__in=guest_ids, starts_at__lt=before)
        .values("guest_id", "status")
        .annotate(n=Count("id"))
        .order_by()
    )
    for row in rows:
        out.setdefault(row["guest_id"], {})[row["status"]] = row["n"]
    return out


def active_reservations_for_day(location: Any, day: date) -> list[Reservation]:
    return [
        r
        for r in reservations_for_day(location, day)
        if r.status in (ReservationStatus.BOOKED, ReservationStatus.CONFIRMED)
    ]


# --- Live floor (FOH-02) -----------------------------------------------------------------------


@dataclass
class TableState:
    table: Table
    # available | reserved | seated | ordered | mains_out | check_dropped | paid | needs_cleaning
    state: str
    seating: Seating | None
    upcoming: Reservation | None


def floor_state(location: Any, *, at: datetime, window_minutes: int = 60) -> list[TableState]:
    table_list = list(tables(location).select_related("section", "floor_plan"))
    seating_by_table: dict[UUID, Seating] = {}
    for active in active_seatings(location):
        for t in active.tables.all():
            seating_by_table[t.id] = active
    window = DateTimeTZRange(at, at + timedelta(minutes=window_minutes))
    upcoming: dict[UUID, Reservation] = {}
    holds = (
        ReservationTable.objects.filter(
            table__location=location, active=True, period__overlap=window
        )
        .filter(Q(reservation__status__in=ACTIVE_RESERVATION) & ~Q(reservation__status="seated"))
        .select_related("reservation__guest")
        .order_by("period")
    )
    for hold in holds:
        upcoming.setdefault(hold.table_id, hold.reservation)
    rows = []
    for t in table_list:
        seating = seating_by_table.get(t.id)
        if seating is not None:
            state = seating.status
        elif t.needs_cleaning:
            state = "needs_cleaning"
        elif t.id in upcoming:
            state = "reserved"
        else:
            state = "available"
        rows.append(TableState(table=t, state=state, seating=seating, upcoming=upcoming.get(t.id)))
    return rows
