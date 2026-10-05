"""Read side of the public surfaces. Every function takes an already-resolved location (from a
slug or a verified token); nothing here looks anything up by a bare client-supplied id."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db.models import QuerySet

from apps.core import errors
from apps.core.lookups import get_or_404
from apps.floor import selectors as floor
from apps.floor import services as floor_services
from apps.menu import selectors as menu
from apps.orders import selectors as orders_selectors

from .models import DepositHold, DepositStatus, GuestOrder, GuestOrderStatus, PublicSettings

SLUG_QUERY_MAX = 80


def settings_by_slug(slug: str) -> PublicSettings:
    """The location behind a public slug. Unknown slugs are a plain 404."""
    if not slug or len(slug) > SLUG_QUERY_MAX:
        raise errors.NotFound()
    found = (
        PublicSettings.objects.select_related("location", "location__organization")
        .filter(public_slug=slug.lower())
        .first()
    )
    if found is None:
        raise errors.NotFound()
    return found


def settings_for_location(location: Any) -> PublicSettings | None:
    return PublicSettings.objects.filter(
        organization_id=location.organization_id, location=location
    ).first()


def deposit_for_reservation(reservation_id: UUID, location: Any) -> DepositHold | None:
    return DepositHold.objects.filter(
        organization_id=location.organization_id, location=location, reservation_id=reservation_id
    ).first()


def lock_deposit(hold_id: UUID) -> DepositHold:
    return DepositHold.objects.select_for_update().select_related("location").get(pk=hold_id)


def stale_pending_deposits(cutoff: datetime) -> QuerySet[DepositHold]:
    return DepositHold.objects.filter(
        status=DepositStatus.PENDING, created_at__lt=cutoff
    ).select_related("location", "reservation")


# --- Availability (FOH-05) ----------------------------------------------------------------------


@dataclass(frozen=True)
class Slot:
    starts_at: datetime
    available: bool


def local_slots(config: PublicSettings, day: date) -> list[datetime]:
    """The bookable start times of a local calendar day, before availability is checked."""
    tz = ZoneInfo(config.location.timezone)
    if day.weekday() in config.booking_closed_weekdays:
        return []
    step = timedelta(minutes=config.booking_slot_minutes)
    current = datetime.combine(day, config.booking_first_slot, tzinfo=tz)
    last = datetime.combine(day, config.booking_last_slot, tzinfo=tz)
    out: list[datetime] = []
    while current <= last:
        out.append(current)
        current += step
    return out


def booking_window(config: PublicSettings, now: datetime) -> tuple[datetime, datetime]:
    """Earliest and latest start a guest may book (min notice, max days ahead)."""
    earliest = now + timedelta(minutes=config.booking_min_notice_minutes)
    latest = now + timedelta(days=config.booking_max_days_ahead)
    return earliest, latest


def is_bookable_start(config: PublicSettings, starts_at: datetime, now: datetime) -> bool:
    earliest, latest = booking_window(config, now)
    if not earliest <= starts_at <= latest:
        return False
    local = starts_at.astimezone(ZoneInfo(config.location.timezone))
    return any(slot == local for slot in local_slots(config, local.date()))


def free_tables(config: PublicSettings, starts_at: datetime, party_size: int) -> list[Any]:
    """Tables a booking of this size could take at this time (existing holds respected)."""
    reservation_rules = floor_services.settings_for(config.location)
    if not floor.slot_has_capacity(config.location, reservation_rules, starts_at, party_size):
        return []
    duration = floor_services.duration_for(reservation_rules, party_size)
    return floor.available_tables(config.location, starts_at, duration, party_size)


def availability(config: PublicSettings, day: date, party_size: int, now: datetime) -> list[Slot]:
    earliest, latest = booking_window(config, now)
    slots: list[Slot] = []
    for starts_at in local_slots(config, day):
        if not earliest <= starts_at <= latest:
            slots.append(Slot(starts_at=starts_at, available=False))
            continue
        slots.append(
            Slot(starts_at=starts_at, available=bool(free_tables(config, starts_at, party_size)))
        )
    return slots


def deposit_amount(config: PublicSettings, starts_at: datetime, party_size: int) -> int:
    """The deposit this booking owes under the location's rules (0 = none)."""
    per_cover = int(config.deposit_per_cover)
    if per_cover <= 0 or party_size < config.deposit_min_party_size:
        return 0
    local_day = starts_at.astimezone(ZoneInfo(config.location.timezone)).date()
    if config.deposit_dates and local_day not in config.deposit_dates:
        return 0
    return per_cover * party_size


# --- Guest menu and orders (FOH-06) -------------------------------------------------------------


def public_menu(
    location: Any, *, at: datetime, exclude_allergens: set[str], dietary: set[str]
) -> dict[str, Any]:
    """The menu a guest may see: what is offered now at this location, minus anything with an
    excluded allergen or missing a wanted dietary tag. No station, course, tax or cost data."""
    catalog = menu.catalog_for_location(location, at=at)
    open_menus = {m.id for m in catalog.menus if m.available_now}
    categories = [c for c in catalog.categories if c.menu_id in open_menus]
    category_ids = {c.id for c in categories}
    kept = [
        i
        for i in catalog.items
        if i.category_id in category_ids
        and not exclude_allergens.intersection(i.allergens)
        and dietary.issubset(i.dietary_tags)
    ]
    items = [
        {
            "id": i.id,
            "category_id": i.category_id,
            "name": i.name,
            "description": i.description,
            "price": i.price,
            "available": not i.is_86d,
            "allergens": i.allergens,
            "dietary_tags": i.dietary_tags,
            "image_url": i.image_url,
            "modifier_group_ids": i.modifier_group_ids,
        }
        for i in kept
    ]
    wanted_groups = {g for i in kept for g in i.modifier_group_ids}
    by_id = {g.id: g for g in catalog.modifier_groups}
    for group_id in list(wanted_groups):  # one level of child groups, like the POS catalog
        group = by_id.get(group_id)
        if group:
            wanted_groups.update(c for o in group.options for c in o.child_group_ids)
    return {
        "currency": catalog.currency,
        "menus": [m for m in catalog.menus if m.id in open_menus],
        "categories": [c for c in categories if any(i.category_id == c.id for i in kept)],
        "items": items,
        "modifier_groups": [g for g in catalog.modifier_groups if g.id in wanted_groups],
    }


def orderable_item_ids(location: Any, *, at: datetime) -> set[UUID]:
    """Items a guest may add: on a menu offered here right now (86'd ones fail later, loudly)."""
    catalog = menu.catalog_for_location(location, at=at)
    open_menus = {m.id for m in catalog.menus if m.available_now}
    category_ids = {c.id for c in catalog.categories if c.menu_id in open_menus}
    return {i.id for i in catalog.items if i.category_id in category_ids}


def guest_orders(location: Any, *, status: str | None = None) -> QuerySet[GuestOrder]:
    qs = GuestOrder.objects.filter(
        organization_id=location.organization_id, location=location
    ).select_related("table")
    if status:
        qs = qs.filter(status=status)
    return qs.order_by("created_at")


def pending_guest_orders(location: Any) -> QuerySet[GuestOrder]:
    return guest_orders(location, status=GuestOrderStatus.PENDING)


def get_guest_order(location: Any, order_id: UUID | str, *, lock: bool = False) -> GuestOrder:
    qs = GuestOrder.objects.filter(organization_id=location.organization_id, location=location)
    if lock:
        qs = qs.select_for_update()
    return get_or_404(qs, order_id)


def guest_order_by_client_id(location: Any, client_id: UUID) -> GuestOrder | None:
    return GuestOrder.objects.filter(
        organization_id=location.organization_id, location=location, client_id=client_id
    ).first()


def check_has_pending_guest_order(location: Any, check_id: UUID) -> bool:
    return pending_guest_orders(location).filter(check_id=check_id).exists()


def guest_order_rows(
    location: Any, *, status: str | None = None, order_id: UUID | None = None
) -> list[dict[str, Any]]:
    """Guest orders with their lines, for the staff confirmation list."""
    rows: list[dict[str, Any]] = []
    orders = guest_orders(location, status=status)
    if order_id is not None:
        orders = orders.filter(pk=order_id)
    for order in orders:
        lines = orders_selectors.items_by_ids(location, [UUID(i) for i in order.item_ids])
        rows.append(
            {
                "id": order.id,
                "status": order.status,
                "table_id": order.table_id,
                "table_name": order.table.name,
                "check_id": order.check_id,
                "note": order.note,
                "created_at": order.created_at,
                "decided_at": order.decided_at,
                "items": [
                    {
                        "id": i.id,
                        "name": i.name,
                        "quantity": i.quantity,
                        "modifiers": [m["name"] for m in i.modifiers],
                        "notes": i.notes,
                        "allergy": i.allergy,
                        "status": i.status,
                    }
                    for i in lines
                ],
            }
        )
    return rows
