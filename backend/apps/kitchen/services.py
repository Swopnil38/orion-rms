"""Kitchen tickets (KDS-01..05).

Tickets are created synchronously right after a send commits (Architecture §7.1, < 1 s to the
screen). Each send makes one ticket per station that has items, plus one whole ticket per expo
station. Item keys no station routes go to expo.
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core import errors, realtime
from apps.core.events import publish
from apps.orders import selectors as orders_selectors
from apps.orders import services as orders

from . import selectors
from .events import TicketCompleted, TicketCreated
from .models import Station, Ticket, TicketItem, TicketItemStatus, TicketStatus

logger = logging.getLogger(__name__)
NO_TICKET = "none"


def _actor(actor: Any) -> Any:
    return actor if getattr(actor, "pk", None) else None


def _changed(ticket: Ticket, kind: str) -> None:
    realtime.broadcast(
        ticket.location_id,
        "kitchen",
        kind,
        {
            "ticket_id": str(ticket.id),
            "station_id": str(ticket.station_id),
            "version": ticket.version,
        },
    )


def _modifier_lines(modifiers: list[dict[str, Any]]) -> list[str]:
    return [("  " if m.get("parent") else "") + str(m["name"]) for m in modifiers]


# --- Stations ----------------------------------------------------------------------------------


@transaction.atomic
def save_station(*, location: Any, data: dict[str, Any], station: Station | None = None) -> Station:
    target = station or Station(organization_id=location.organization_id, location=location)
    for key in (
        "name",
        "routes",
        "is_expo",
        "sort_order",
        "amber_after",
        "orange_after",
        "red_after",
        "is_active",
    ):
        if key in data:
            setattr(target, key, data[key])
    if not (0 < target.amber_after < target.orange_after < target.red_after):
        raise errors.ValidationError(
            "Aging thresholds must increase: amber, then orange, then red.",
            fields={"amber_after": ["Check the order."]},
        )
    target.routes = sorted({r for r in target.routes if r and r != NO_TICKET})
    target.save()
    return target


# --- Creating tickets --------------------------------------------------------------------------


def create_tickets(
    *, location: Any, check_id: UUID, item_ids: list[UUID], batch_id: UUID
) -> list[Ticket]:
    """Route sent items to stations. Idempotent per (send, station)."""
    items = [
        i
        for i in orders_selectors.items_by_ids(location, item_ids)
        if i.station != NO_TICKET and i.status == "sent"
    ]
    if not items:
        return []
    stations = list(selectors.stations(location))
    expo = [s for s in stations if s.is_expo]
    routed: dict[UUID, list[Any]] = {}
    for item in items:
        targets = [s for s in stations if not s.is_expo and item.station in s.routes]
        if not targets:
            targets = expo  # nobody makes it: expo still sees it
        for station in targets:
            routed.setdefault(station.id, []).append(item)
    for station in expo:
        routed[station.id] = items  # expo sees whole tickets
    by_id = {s.id: s for s in stations}
    check = items[0].check_ref
    created: list[Ticket] = []
    for station_id, station_items in routed.items():
        try:
            with transaction.atomic():
                ticket = Ticket.objects.create(
                    organization_id=location.organization_id,
                    location=location,
                    station=by_id[station_id],
                    batch_id=batch_id,
                    check_ref=check,
                    check_number=check.number,
                    mode=check.mode,
                    table_label=check.table_label,
                    server_name=check.server.full_name.split(" ")[0],
                    fired_at=min(i.sent_at for i in station_items if i.sent_at) or timezone.now(),
                )
                TicketItem.objects.bulk_create(
                    [
                        TicketItem(
                            organization_id=location.organization_id,
                            ticket=ticket,
                            order_item=i,
                            name=i.name,
                            quantity=i.quantity,
                            seat=i.seat,
                            course=i.course,
                            modifiers=_modifier_lines(i.modifiers),
                            notes=i.notes,
                            allergy=i.allergy,
                        )
                        for i in station_items
                    ]
                )
        except IntegrityError:
            continue  # already created for this send
        created.append(ticket)
        _changed(ticket, "ticket.created")
        publish(
            TicketCreated(
                organization_id=location.organization_id,
                location_id=location.id,
                ticket_id=ticket.id,
                station_id=ticket.station_id,
            )
        )
    return created


# --- Working tickets ---------------------------------------------------------------------------


def _lock_ticket(ticket: Ticket) -> Ticket:
    return (
        Ticket.objects.select_for_update().select_related("station", "location").get(pk=ticket.pk)
    )


@transaction.atomic
def start_ticket(*, ticket: Ticket) -> Ticket:
    ticket = _lock_ticket(ticket)
    if ticket.status == TicketStatus.NEW:
        ticket.status = TicketStatus.IN_PROGRESS
        ticket.started_at = timezone.now()
        ticket.version += 1
        ticket.save()
        _changed(ticket, "ticket.updated")
    return ticket


@transaction.atomic
def acknowledge_allergy(*, item: TicketItem, actor: Any = None) -> TicketItem:
    """KDS-04: allergy items must be acknowledged before they can be bumped."""
    ticket = _lock_ticket(item.ticket)
    item = TicketItem.objects.select_for_update().get(pk=item.pk)
    if not item.allergy:
        raise errors.ValidationError("This item has no allergy note.", code="no_allergy")
    if item.allergy_acknowledged_at is None:
        item.allergy_acknowledged_at = timezone.now()
        item.allergy_acknowledged_by = _actor(actor)
        item.save()
        ticket.version += 1
        ticket.save(update_fields=["version", "updated_at"])
        _changed(ticket, "ticket.updated")
    return item


def _require_acknowledged(items: list[TicketItem]) -> None:
    unacked = [i for i in items if i.allergy and i.allergy_acknowledged_at is None]
    if unacked:
        raise errors.BusinessRuleViolation(
            f"Acknowledge the allergy on {unacked[0].name} first.",
            code="allergy_not_acknowledged",
            fields={"items": [str(i.id) for i in unacked]},
        )


@transaction.atomic
def bump_item(*, item: TicketItem, actor: Any = None) -> Ticket:
    ticket = _lock_ticket(item.ticket)
    item = TicketItem.objects.select_for_update().get(pk=item.pk)
    if item.status != TicketItemStatus.PENDING:
        return ticket
    _require_acknowledged([item])
    item.status = TicketItemStatus.DONE
    item.done_at = timezone.now()
    item.save()
    return _after_item_change(ticket)


@transaction.atomic
def bump_ticket(*, ticket: Ticket, actor: Any = None) -> Ticket:
    ticket = _lock_ticket(ticket)
    if ticket.status == TicketStatus.DONE:
        return ticket
    pending = list(
        TicketItem.objects.select_for_update().filter(
            ticket=ticket, status=TicketItemStatus.PENDING
        )
    )
    _require_acknowledged(pending)
    now = timezone.now()
    for item in pending:
        item.status = TicketItemStatus.DONE
        item.done_at = now
    TicketItem.objects.bulk_update(pending, ["status", "done_at", "updated_at"])
    return _after_item_change(ticket)


def _after_item_change(ticket: Ticket) -> Ticket:
    still_pending = TicketItem.objects.filter(
        ticket=ticket, status=TicketItemStatus.PENDING
    ).exists()
    ticket.version += 1
    if not still_pending and ticket.status != TicketStatus.DONE:
        now = timezone.now()
        ticket.status = TicketStatus.DONE
        ticket.done_at = now
        ticket.save()
        _completed(ticket)
        _changed(ticket, "ticket.bumped")
    else:
        if ticket.status == TicketStatus.NEW:
            ticket.status = TicketStatus.IN_PROGRESS
            ticket.started_at = timezone.now()
        ticket.save()
        _changed(ticket, "ticket.updated")
    return ticket


def _completed(ticket: Ticket) -> None:
    location = ticket.location
    item_ids = list(
        TicketItem.objects.filter(ticket=ticket, status=TicketItemStatus.DONE).values_list(
            "order_item_id", flat=True
        )
    )
    publish(
        TicketCompleted(
            organization_id=ticket.organization_id,
            location_id=ticket.location_id,
            ticket_id=ticket.id,
            check_id=ticket.check_ref_id,
            station_id=ticket.station_id,
            seconds=int((ticket.done_at - ticket.fired_at).total_seconds())
            if ticket.done_at
            else 0,
        )
    )
    if ticket.station.is_expo:
        courses = set(TicketItem.objects.filter(ticket=ticket).values_list("course", flat=True))
        if "main" in courses:
            orders.mark_mains_out(location=location, check_id=ticket.check_ref_id)
        return
    orders.mark_items_made(location=location, item_ids=item_ids)
    batch_open = (
        Ticket.objects.filter(batch_id=ticket.batch_id, station__is_expo=False)
        .exclude(status=TicketStatus.DONE)
        .exists()
    )
    if not batch_open:
        realtime.broadcast(
            ticket.location_id,
            "pos",
            "item.ready",
            {"check_id": str(ticket.check_ref_id), "batch_id": str(ticket.batch_id)},
        )
        has_expo = Ticket.objects.filter(batch_id=ticket.batch_id, station__is_expo=True).exists()
        courses = set(
            TicketItem.objects.filter(ticket__batch_id=ticket.batch_id).values_list(
                "course", flat=True
            )
        )
        if not has_expo and "main" in courses:
            orders.mark_mains_out(location=location, check_id=ticket.check_ref_id)


@transaction.atomic
def recall_last(*, station: Station, actor: Any = None) -> Ticket:
    """KDS-05: bring back the most recently bumped ticket at this station."""
    ticket = selectors.last_bumped(station)
    if ticket is None:
        raise errors.NotFound("Nothing to recall.")
    ticket = _lock_ticket(ticket)
    TicketItem.objects.filter(ticket=ticket, status=TicketItemStatus.DONE).update(
        status=TicketItemStatus.PENDING, done_at=None, updated_at=timezone.now()
    )
    ticket.status = TicketStatus.IN_PROGRESS
    ticket.done_at = None
    ticket.recalled_at = timezone.now()
    ticket.collected_at = None  # back in the kitchen: the number is no longer ready to call
    ticket.version += 1
    ticket.save()
    _changed(ticket, "ticket.recalled")
    return ticket


def void_items(*, location: Any, order_item_ids: list[UUID]) -> None:
    """An order item was voided after sending: strike it from every ticket."""
    with transaction.atomic():
        items = list(
            TicketItem.objects.select_for_update()
            .select_related("ticket")
            .filter(organization_id=location.organization_id, order_item_id__in=order_item_ids)
            .exclude(status=TicketItemStatus.VOIDED)
        )
        tickets = {i.ticket_id: i.ticket for i in items}
        for item in items:
            item.status = TicketItemStatus.VOIDED
        TicketItem.objects.bulk_update(items, ["status", "updated_at"])
        for ticket in tickets.values():
            locked = _lock_ticket(ticket)
            if locked.status != TicketStatus.DONE:
                _after_item_change(locked)


@transaction.atomic
def collect_order(*, location: Any, check_id: UUID, actor: Any = None) -> int:
    """J-02: the customer took their counter order; expo stops calling its number.

    Marks every ticket of the check collected. Only a ready order can be collected (every ticket
    bumped). Collecting again is a no-op. Returns how many tickets changed.
    """
    group = list(
        selectors.tickets(location)
        .select_for_update()
        .filter(check_ref_id=check_id, mode="counter")
        .order_by("created_at")
    )
    if not group:
        raise errors.NotFound("That counter order was not found.")
    pending = [t for t in group if t.collected_at is None]
    if not pending:
        return 0
    if any(t.status != TicketStatus.DONE for t in group):
        raise errors.BusinessRuleViolation(
            "This order is not ready yet.", code="order_not_ready", fields={}
        )
    now = timezone.now()
    for ticket in pending:
        ticket.collected_at = now
        ticket.version += 1
        ticket.save(update_fields=["collected_at", "version", "updated_at"])
    realtime.broadcast(
        location.id,
        "kitchen",
        "order.collected",
        {"check_id": str(check_id), "station_id": str(pending[0].station_id)},
    )
    return len(pending)
