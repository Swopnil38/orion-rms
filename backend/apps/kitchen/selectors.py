from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from django.db.models import (
    Aggregate,
    Count,
    DurationField,
    ExpressionWrapper,
    F,
    Max,
    Prefetch,
    QuerySet,
)
from django.utils import timezone

from apps.core.lookups import get_or_404

from .models import Station, Ticket, TicketItem, TicketItemStatus, TicketStatus

RECENT_DONE = timedelta(minutes=10)
# A counter order nobody collected for this long stops showing (the shift ended).
COUNTER_WINDOW = timedelta(hours=12)


def stations(location: Any) -> QuerySet[Station]:
    return Station.objects.filter(
        organization_id=location.organization_id, location=location, is_active=True
    ).order_by("sort_order", "name")


def get_station(location: Any, station_id: UUID | str) -> Station:
    return get_or_404(stations(location), station_id)


def tickets(location: Any) -> QuerySet[Ticket]:
    return Ticket.objects.filter(organization_id=location.organization_id, location=location)


def get_ticket(location: Any, ticket_id: UUID | str) -> Ticket:
    return get_or_404(tickets(location).select_related("station"), ticket_id)


def get_ticket_item(location: Any, item_id: UUID | str) -> TicketItem:
    return get_or_404(
        TicketItem.objects.filter(
            organization_id=location.organization_id, ticket__location=location
        ).select_related("ticket"),
        item_id,
    )


def station_board(station: Station, *, include_done: bool = False) -> list[Ticket]:
    """Open tickets oldest fire time first (KDS-02); optionally the last few minutes' done ones."""
    qs = (
        Ticket.objects.filter(station=station)
        .prefetch_related(
            Prefetch("items", queryset=TicketItem.objects.order_by("course", "seat", "created_at"))
        )
        .order_by("fired_at", "created_at")
    )
    if include_done:
        cutoff = timezone.now() - RECENT_DONE
        return list(qs.exclude(status=TicketStatus.DONE)) + list(
            qs.filter(status=TicketStatus.DONE, done_at__gte=cutoff).order_by("-done_at")
        )
    return list(qs.exclude(status=TicketStatus.DONE))


def ready_order_items(location: Any, order_item_ids: list[UUID]) -> set[UUID]:
    """Order items a (non-expo) station has bumped: expo shows them as ready."""
    return set(
        TicketItem.objects.filter(
            organization_id=location.organization_id,
            ticket__location=location,
            ticket__station__is_expo=False,
            order_item_id__in=order_item_ids,
            status=TicketItemStatus.DONE,
        ).values_list("order_item_id", flat=True)
    )


def last_bumped(station: Station) -> Ticket | None:
    return (
        Ticket.objects.filter(station=station, status=TicketStatus.DONE)
        .order_by("-done_at")
        .first()
    )


@dataclass(frozen=True)
class AllDayRow:
    name: str
    quantity: int


def all_day(station: Station) -> list[AllDayRow]:
    """KDS-05: how many of each item are still to make across open tickets."""
    totals: dict[str, int] = defaultdict(int)
    for name, qty in TicketItem.objects.filter(
        ticket__station=station,
        ticket__status__in=(TicketStatus.NEW, TicketStatus.IN_PROGRESS),
        status=TicketItemStatus.PENDING,
    ).values_list("name", "quantity"):
        totals[name] += qty
    return [AllDayRow(name=n, quantity=q) for n, q in sorted(totals.items(), key=lambda kv: -kv[1])]


def aging(station: Station, ticket: Ticket, *, now: Any = None) -> str:
    """KDS-03 colour for a ticket's age."""
    seconds = ((now or timezone.now()) - ticket.fired_at).total_seconds()
    if seconds >= station.red_after:
        return "red"
    if seconds >= station.orange_after:
        return "orange"
    if seconds >= station.amber_after:
        return "amber"
    return "green"


def ticket_minutes(location: Any, since: Any, until: Any = None) -> list[float]:
    """Fire-to-done minutes of finished tickets fired in [since, until) (FIN-02)."""
    qs = tickets(location).filter(
        fired_at__gte=since, done_at__isnull=False, station__is_expo=False
    )
    if until is not None:
        qs = qs.filter(fired_at__lt=until)
    return [
        (done - fired).total_seconds() / 60
        for fired, done in qs.values_list("fired_at", "done_at")
        if done is not None
    ]


# --- Pacing inputs (KDS-07, AI-NEXUS) ----------------------------------------------------------


class _Median(Aggregate):
    """Postgres ``percentile_cont(0.5)``; works on intervals as well as numbers."""

    function = "percentile_cont"
    name = "median"
    template = "%(function)s(0.5) WITHIN GROUP (ORDER BY %(expressions)s)"


@dataclass(frozen=True)
class CookTime:
    item_id: UUID  # menu item
    name: str
    median_seconds: int
    samples: int


def cook_times(location: Any, *, since: datetime) -> dict[UUID, CookTime]:
    """Median sent→done seconds per menu item over items bumped at a cooking station since
    ``since`` (expo and voided items excluded). One grouped query."""
    rows = (
        TicketItem.objects.filter(
            organization_id=location.organization_id,
            ticket__location=location,
            ticket__station__is_expo=False,
            ticket__fired_at__gte=since,
            status=TicketItemStatus.DONE,
            done_at__isnull=False,
        )
        .annotate(
            menu_item_id=F("order_item__item_id"),
            took=ExpressionWrapper(F("done_at") - F("ticket__fired_at"), DurationField()),
        )
        .values("menu_item_id")
        .annotate(
            median=_Median("took", output_field=DurationField()),
            samples=Count("id"),
            item_name=Max("name"),
        )
        .order_by()
    )
    return {
        r["menu_item_id"]: CookTime(
            item_id=r["menu_item_id"],
            name=r["item_name"],
            median_seconds=max(int(r["median"].total_seconds()), 0),
            samples=r["samples"],
        )
        for r in rows
    }


def open_cooking_tickets(location: Any) -> list[Ticket]:
    """Open tickets at cooking (non-expo) stations, oldest first. Each has ``pending_items``
    (pending ticket items annotated with ``menu_item_id``)."""
    pending = TicketItem.objects.filter(status=TicketItemStatus.PENDING).annotate(
        menu_item_id=F("order_item__item_id")
    )
    return list(
        tickets(location)
        .filter(station__is_expo=False, station__is_active=True)
        .exclude(status=TicketStatus.DONE)
        .select_related("station")
        .prefetch_related(Prefetch("items", queryset=pending, to_attr="pending_items"))
        .order_by("fired_at", "created_at")
    )


def location_ids_with_open_tickets() -> set[UUID]:
    """For the pacing beat task: where is the kitchen busy right now?"""
    return set(
        Ticket.objects.exclude(status=TicketStatus.DONE)
        .values_list("location_id", flat=True)
        .distinct()
    )


# --- Counter orders: the expo "call the number" screen (J-02) ----------------------------------


@dataclass(frozen=True)
class CounterLine:
    name: str
    quantity: int


@dataclass(frozen=True)
class CounterOrder:
    check_id: UUID
    number: int
    fired_at: datetime
    ready_at: datetime | None
    items: list[CounterLine]


def counter_orders(
    location: Any, *, now: datetime | None = None
) -> tuple[list[CounterOrder], list[CounterOrder]]:
    """Uncollected counter orders as (preparing, ready).

    An order is ready when every ticket made for it, at every station including expo, is bumped.
    Ready orders come oldest first (the one waiting longest is called first).
    """
    now = now or timezone.now()
    rows = (
        tickets(location)
        .filter(mode="counter", collected_at__isnull=True, fired_at__gte=now - COUNTER_WINDOW)
        .prefetch_related(
            Prefetch("items", queryset=TicketItem.objects.order_by("course", "seat", "created_at"))
        )
        .order_by("fired_at", "created_at")
    )
    by_check: dict[UUID, list[Ticket]] = {}
    for ticket in rows:
        by_check.setdefault(ticket.check_ref_id, []).append(ticket)
    preparing: list[CounterOrder] = []
    ready: list[CounterOrder] = []
    for check_id, group in by_check.items():
        seen: set[UUID] = set()
        lines: dict[str, int] = {}
        for ticket in group:
            for item in ticket.items.all():
                if item.status == TicketItemStatus.VOIDED or item.order_item_id in seen:
                    continue
                seen.add(item.order_item_id)
                lines[item.name] = lines.get(item.name, 0) + item.quantity
        if not lines:
            continue
        done = all(t.status == TicketStatus.DONE for t in group)
        order = CounterOrder(
            check_id=check_id,
            number=group[0].check_number,
            fired_at=min(t.fired_at for t in group),
            ready_at=max((t.done_at for t in group if t.done_at), default=None) if done else None,
            items=[CounterLine(name=n, quantity=q) for n, q in lines.items()],
        )
        (ready if done else preparing).append(order)
    ready.sort(key=lambda o: o.ready_at or o.fired_at)
    return preparing, ready
