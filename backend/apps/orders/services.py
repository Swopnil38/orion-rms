"""Checks and order items (POS-01..03, POS-05, POS-06, POS-09).

Every change locks the check row, reprices it server-side with ``price_check`` and bumps
``version``. Clients never send prices: the server snapshots the menu price, modifiers and tax rate
when an item is added.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.accounts import permissions as perms
from apps.accounts import selectors as accounts_selectors
from apps.accounts import services as accounts
from apps.audit import services as audit
from apps.core import errors, realtime
from apps.core.events import publish
from apps.core.time import business_day
from apps.floor import selectors as floor_selectors
from apps.floor import services as floor
from apps.guests import selectors as guest_selectors
from apps.guests import services as guests
from apps.menu import selectors as menu

from . import pricing, selectors
from .events import (
    CheckChanged,
    CheckClosed,
    CheckReopened,
    CheckVoided,
    OrderItemsSent,
    OrderItemVoided,
)
from .models import (
    ACTIVE_ITEM_STATUSES,
    AppliedDiscount,
    Check,
    CheckMode,
    CheckStatus,
    DiscountKind,
    ItemStatus,
    OrderItem,
    OrderSettings,
)

FIELD_LIMITS = {"notes": 200, "allergy": 200}


# --- Helpers -----------------------------------------------------------------------------------


def _actor_id(actor: Any) -> int | None:
    return getattr(actor, "pk", None)


def _require_open(check: Check) -> None:
    if check.status != CheckStatus.OPEN:
        raise errors.InvalidTransition("This check is closed.", code="check_closed")


def _lock(check: Check) -> Check:
    return Check.objects.select_for_update().get(pk=check.pk)


def _touch(check: Check) -> Check:
    """Reprice, bump the version and tell every POS at the location."""
    price_check(check)
    check.version += 1
    check.save(update_fields=["version", "updated_at"])
    realtime.broadcast(
        check.location_id,
        "pos",
        "check.updated",
        {"check_id": str(check.id), "version": check.version, "status": check.status},
    )
    publish(
        CheckChanged(
            organization_id=check.organization_id,
            location_id=check.location_id,
            check_id=check.id,
            version=check.version,
        )
    )
    return check


def settings_for(location: Any) -> OrderSettings:
    found, _ = OrderSettings.objects.get_or_create(
        location=location, defaults={"organization_id": location.organization_id}
    )
    return found


@transaction.atomic
def update_settings(*, location: Any, data: dict[str, Any], actor: Any = None) -> OrderSettings:
    current = settings_for(location)
    allowed = {
        "auto_gratuity_party_size",
        "auto_gratuity_bp",
        "service_charge_taxable",
        "discount_limit_without_approval_bp",
        "tip_presets_bp",
    }
    before = {k: getattr(current, k) for k in allowed}
    for key, value in data.items():
        if key in allowed:
            setattr(current, key, value)
    current.save()
    audit.record(
        organization_id=location.organization_id,
        location_id=location.id,
        actor_id=_actor_id(actor),
        action="orders.settings_changed",
        object_type="order_settings",
        object_id=str(current.id),
        before=before,
        after={k: getattr(current, k) for k in allowed},
    )
    return current


# --- Pricing (POS-06) --------------------------------------------------------------------------


def price_check(check: Check) -> Check:
    """Recompute every line and the check totals from the stored snapshots. Saves both."""
    items = list(selectors.active_items(check))
    applied = list(
        AppliedDiscount.objects.filter(check_ref=check, removed_at__isnull=True).order_by(
            "created_at"
        )
    )
    active_ids = {i.id for i in items}
    applied = [a for a in applied if a.order_item_id is None or a.order_item_id in active_ids]
    config = selectors.order_settings(check.location)
    gratuity = (
        config.auto_gratuity_bp
        if config.auto_gratuity_party_size and check.covers >= config.auto_gratuity_party_size
        else 0
    )
    result = pricing.price(
        [
            pricing.LineIn(
                key=str(i.id),
                gross=(int(i.unit_price) + int(i.modifiers_total)) * i.quantity,
                tax_rate_bp=i.tax_rate_bp,
            )
            for i in items
        ],
        [
            pricing.DiscountIn(
                kind=a.kind,
                value=a.value,
                line_key=str(a.order_item_id) if a.order_item_id else None,
                comp=a.is_comp,
            )
            for a in applied
        ],
        prices_include_tax=check.prices_include_tax,
        service_charge_bp=gratuity,
        service_charge_taxable=config.service_charge_taxable,
    )
    for item in items:
        line = result.lines[str(item.id)]
        item.line_subtotal = line.gross
        item.line_discount = line.discount
        item.line_service_charge = line.service_charge
        item.line_tax = line.tax
        item.line_total = line.total
        item.is_comp = any(a.is_comp and a.order_item_id == item.id for a in applied)
    OrderItem.objects.bulk_update(
        items,
        [
            "line_subtotal",
            "line_discount",
            "line_service_charge",
            "line_tax",
            "line_total",
            "is_comp",
        ],
    )
    for a, amount in zip(applied, result.discount_amounts, strict=True):
        if a.amount != amount:
            a.amount = amount
            a.save(update_fields=["amount", "updated_at"])
    check.subtotal = result.subtotal
    check.discount_total = result.discount_total
    check.service_charge_total = result.service_charge_total
    check.tax_total = result.tax_total
    check.total = result.total
    check.save(
        update_fields=[
            "subtotal",
            "discount_total",
            "service_charge_total",
            "tax_total",
            "total",
            "updated_at",
        ]
    )
    return check


# --- Opening checks (POS-01, POS-02) -----------------------------------------------------------


def _next_number(location: Any, day: Any) -> int:
    settings_row = OrderSettings.objects.select_for_update().get(pk=settings_for(location).pk)
    del settings_row  # the lock serializes numbering per location
    current = Check.objects.filter(location=location, business_day=day).aggregate(m=Max("number"))
    return int(current["m"] or 0) + 1


@transaction.atomic
def open_check(
    *,
    location: Any,
    actor: Any,
    mode: str = CheckMode.TABLE,
    seating_id: UUID | None = None,
    table_label: str = "",
    covers: int = 1,
    guest_id: UUID | None = None,
    notes: str = "",
    client_id: UUID | None = None,
    source: str = "pos",
    external_ref: str = "",
) -> Check:
    """Open a check. Replaying the same ``client_id`` returns the same check (offline sync)."""
    if client_id is not None:
        existing = Check.objects.filter(pk=client_id).first()
        if existing is not None:
            if existing.location_id != location.id:
                raise errors.Conflict("That id is already used.", code="id_conflict")
            return existing
    if mode not in CheckMode.values:
        raise errors.ValidationError(fields={"mode": ["Unknown mode."]})
    if covers < 1:
        raise errors.ValidationError(fields={"covers": ["At least one guest."]})
    if seating_id is not None:
        seating = floor_selectors.get_seating(location, seating_id)
        if seating.status == "closed":
            raise errors.InvalidTransition("That party has left.", code="seating_closed")
        table_label = table_label or ", ".join(sorted(t.name for t in seating.tables.all()))
        covers = seating.covers
        guest_id = guest_id or seating.guest_id
        reservation = seating.reservation
        if reservation is not None:
            extra = " · ".join(x for x in [reservation.occasion, reservation.notes] if x)
            notes = " · ".join(x for x in [notes, extra] if x)
    if guest_id is not None:
        guest = guest_selectors.get_guest(location.organization, guest_id)
        if guest.allergies:
            notes = " · ".join(x for x in [notes, "Allergies: " + ", ".join(guest.allergies)] if x)
    now = timezone.now()
    day = business_day(location, now)
    kwargs: dict[str, Any] = {"pk": client_id} if client_id is not None else {}
    check = Check.objects.create(
        **kwargs,
        organization_id=location.organization_id,
        location=location,
        number=_next_number(location, day),
        business_day=day,
        mode=mode,
        seating_id=seating_id,
        table_label=table_label[:60],
        server=actor,
        guest_id=guest_id,
        covers=covers,
        notes=notes,
        source=source,
        external_ref=external_ref[:80],
        prices_include_tax=location.prices_include_tax,
        opened_at=now,
        created_by=actor,
    )
    return _touch(check)


@transaction.atomic
def update_check(*, check: Check, data: dict[str, Any]) -> Check:
    check = _lock(check)
    _require_open(check)
    if "covers" in data:
        if int(data["covers"]) < 1:
            raise errors.ValidationError(fields={"covers": ["At least one guest."]})
        check.covers = int(data["covers"])
    for key in ("notes", "table_label"):
        if key in data:
            setattr(check, key, data[key])
    if "guest_id" in data:
        check.guest_id = data["guest_id"]
    check.save()
    return _touch(check)


# --- Items (POS-01) ----------------------------------------------------------------------------


def _price_snapshot(
    location: Any, item_id: UUID, modifiers: list[dict[str, Any]]
) -> dict[str, Any]:
    item = menu.get_item(location.organization, item_id)
    if not item.is_active or item.archived_at is not None:
        raise errors.ValidationError(fields={"item_id": ["This item is not on the menu."]})
    setting = menu.item_settings_for_location(location, [item.id]).get(item.id)
    if setting is not None and setting.is_86d:
        raise errors.Conflict(
            f"{item.name} is 86'd.", code="item_86d", fields={"item_id": [str(item.id)]}
        )
    chosen = menu.resolve_modifiers(item, modifiers)
    rates = menu.tax_rates_for_location(location)
    return {
        "item": item,
        "name": item.name,
        "unit_price": menu.effective_price(item, setting),
        "modifiers": [
            {
                "option_id": str(c.option_id),
                "group_id": str(c.group_id),
                "name": c.name,
                "price_delta": c.price_delta,
                "parent": str(c.parent_option_id) if c.parent_option_id else None,
            }
            for c in chosen
        ],
        "modifiers_total": sum(c.price_delta for c in chosen),
        "tax_rate_bp": rates.get(item.tax_category_id, 0) if item.tax_category_id else 0,
        "station": item.station,
        "default_course": item.course,
    }


def _clean_text(data: dict[str, Any]) -> dict[str, str]:
    return {k: str(data.get(k) or "")[:limit] for k, limit in FIELD_LIMITS.items()}


@transaction.atomic
def add_items(
    *, check: Check, items: list[dict[str, Any]], actor: Any, source: str = "staff"
) -> Check:
    """Add lines. Each line: item_id, quantity, seat, course, modifiers, notes, allergy, id.
    ``source`` is ``staff`` or ``guest`` (QR ordering); guests have no ``actor``.

    A line whose client ``id`` already exists on this check is skipped (replayed request).
    """
    check = _lock(check)
    _require_open(check)
    if not items:
        raise errors.ValidationError(fields={"items": ["Add at least one item."]})
    existing_ids = set(
        OrderItem.objects.filter(pk__in=[i["id"] for i in items if i.get("id")]).values_list(
            "pk", "check_ref_id"
        )
    )
    known = {pk for pk, _ in existing_ids}
    if any(check_id != check.id for _, check_id in existing_ids):
        raise errors.Conflict("That item id is already used.", code="id_conflict")
    order = OrderItem.objects.filter(check_ref=check).aggregate(m=Max("sort_order"))["m"] or 0
    for line in items:
        if line.get("id") and UUID(str(line["id"])) in known:
            continue
        quantity = int(line.get("quantity", 1))
        if quantity < 1:
            raise errors.ValidationError(fields={"quantity": ["Quantity must be at least 1."]})
        snap = _price_snapshot(check.location, line["item_id"], line.get("modifiers") or [])
        order += 1
        kwargs: dict[str, Any] = {"pk": line["id"]} if line.get("id") else {}
        OrderItem.objects.create(
            **kwargs,
            organization_id=check.organization_id,
            check_ref=check,
            item=snap["item"],
            name=snap["name"],
            seat=int(line.get("seat") or 0),
            quantity=quantity,
            course=line.get("course") or snap["default_course"],
            station=snap["station"],
            unit_price=snap["unit_price"],
            modifiers=snap["modifiers"],
            modifiers_total=snap["modifiers_total"],
            tax_rate_bp=snap["tax_rate_bp"],
            added_by=actor if getattr(actor, "pk", None) else None,
            created_by=actor if getattr(actor, "pk", None) else None,
            sort_order=order,
            source=source,
            **_clean_text(line),
        )
    return _touch(check)


@transaction.atomic
def update_item(*, item: OrderItem, data: dict[str, Any]) -> Check:
    check = _lock(item.check_ref)
    _require_open(check)
    item = OrderItem.objects.select_for_update().get(pk=item.pk)
    if item.status not in (ItemStatus.UNSENT, ItemStatus.HELD):
        raise errors.InvalidTransition(
            "Sent items cannot be changed; void and re-ring instead.", code="item_sent"
        )
    if "quantity" in data:
        if int(data["quantity"]) < 1:
            raise errors.ValidationError(fields={"quantity": ["Quantity must be at least 1."]})
        item.quantity = int(data["quantity"])
    for key in ("seat", "course"):
        if key in data and data[key] is not None:
            setattr(item, key, data[key])
    for key, limit in FIELD_LIMITS.items():
        if key in data:
            setattr(item, key, str(data[key] or "")[:limit])
    if "modifiers" in data:
        snap = _price_snapshot(check.location, item.item_id, data["modifiers"] or [])
        item.modifiers = snap["modifiers"]
        item.modifiers_total = snap["modifiers_total"]
    item.save()
    return _touch(check)


# --- Sending and courses (POS-03) --------------------------------------------------------------


def _release(check: Check, items: list[OrderItem]) -> list[OrderItem]:
    """Mark items sent, re-checking 86 status, and hand them to kitchen and inventory."""
    if not items:
        return []
    settings_map = menu.item_settings_for_location(check.location, {i.item_id for i in items})
    gone = [i for i in items if settings_map.get(i.item_id) and settings_map[i.item_id].is_86d]
    if gone:
        raise errors.Conflict(
            f"{gone[0].name} is 86'd. Remove it before sending.",
            code="item_86d",
            fields={"items": [str(i.id) for i in gone]},
        )
    now = timezone.now()
    for item in items:
        item.status = ItemStatus.SENT
        item.sent_at = now
        item.fire_at = None
    OrderItem.objects.bulk_update(items, ["status", "sent_at", "fire_at", "updated_at"])
    ids = tuple(i.id for i in items)
    publish(
        OrderItemsSent(
            organization_id=check.organization_id,
            location_id=check.location_id,
            check_id=check.id,
            item_ids=ids,
        )
    )
    from . import tasks  # Celery task module imports this one

    location_id, str_ids = str(check.location_id), [str(i) for i in ids]
    transaction.on_commit(lambda: tasks.deplete_inventory.delay(location_id, str_ids))
    if check.seating_id:
        floor.set_seating_status(
            seating_id=check.seating_id, location=check.location, status="ordered"
        )
    return items


@transaction.atomic
def send_items(*, check: Check, actor: Any, item_ids: list[UUID] | None = None) -> Check:
    """Send unsent (not held) items, or exactly ``item_ids`` when given. Replays are no-ops."""
    check = _lock(check)
    _require_open(check)
    qs = OrderItem.objects.select_for_update().filter(check_ref=check, status=ItemStatus.UNSENT)
    if item_ids is not None:
        qs = OrderItem.objects.select_for_update().filter(
            check_ref=check, pk__in=item_ids, status__in=(ItemStatus.UNSENT, ItemStatus.HELD)
        )
    _release(check, list(qs.order_by("sort_order")))
    return _touch(check)


@transaction.atomic
def hold_course(*, check: Check, course: str, fire_at: datetime | None = None) -> Check:
    """Hold a course's unsent items, optionally until ``fire_at`` (fire-at-time)."""
    check = _lock(check)
    _require_open(check)
    if fire_at is not None and fire_at <= timezone.now():
        raise errors.ValidationError(fields={"fire_at": ["Pick a time in the future."]})
    OrderItem.objects.filter(
        check_ref=check, course=course, status__in=(ItemStatus.UNSENT, ItemStatus.HELD)
    ).update(status=ItemStatus.HELD, fire_at=fire_at, updated_at=timezone.now())
    return _touch(check)


@transaction.atomic
def fire_course(*, check: Check, course: str, actor: Any = None) -> Check:
    check = _lock(check)
    _require_open(check)
    items = list(
        OrderItem.objects.select_for_update()
        .filter(check_ref=check, course=course, status__in=(ItemStatus.UNSENT, ItemStatus.HELD))
        .order_by("sort_order")
    )
    _release(check, items)
    return _touch(check)


def fire_due_items(*, now: datetime | None = None) -> int:
    """Fire held courses whose fire-at time has passed (beat task). Returns checks fired."""
    now = now or timezone.now()
    due = (
        OrderItem.objects.filter(
            status=ItemStatus.HELD, fire_at__lte=now, check_ref__status=CheckStatus.OPEN
        )
        .values_list("check_ref_id", "course")
        .distinct()
    )
    fired = 0
    for check_id, course in list(due):
        with transaction.atomic():
            check = Check.objects.select_for_update().select_related("location").get(pk=check_id)
            items = list(
                OrderItem.objects.select_for_update().filter(
                    check_ref=check, course=course, status=ItemStatus.HELD, fire_at__lte=now
                )
            )
            if items and check.status == CheckStatus.OPEN:
                _release(check, items)
                _touch(check)
                fired += 1
    return fired


def mark_items_made(*, location: Any, item_ids: list[UUID]) -> None:
    """Called by the kitchen when a ticket is bumped."""
    OrderItem.objects.filter(
        organization_id=location.organization_id,
        check_ref__location=location,
        pk__in=item_ids,
        made_at__isnull=True,
    ).update(made_at=timezone.now())


def mark_mains_out(*, location: Any, check_id: UUID) -> None:
    check = selectors.get_check(location, check_id)
    if check.seating_id and check.status == CheckStatus.OPEN:
        floor.set_seating_status(seating_id=check.seating_id, location=location, status="mains_out")


# --- Voids (POS-05, J-03) ----------------------------------------------------------------------


@transaction.atomic
def void_item(
    *,
    item: OrderItem,
    actor: Any,
    reason: str = "",
    approval_token: str | None = None,
    was_made: bool | None = None,
) -> Check:
    """Remove an unsent item freely; voiding a sent item needs a reason and manager approval."""
    check = _lock(item.check_ref)
    _require_open(check)
    item = OrderItem.objects.select_for_update().get(pk=item.pk)
    if item.status in (ItemStatus.REMOVED, ItemStatus.VOIDED):
        return check  # replayed
    if item.status in (ItemStatus.UNSENT, ItemStatus.HELD):
        item.status = ItemStatus.REMOVED
        item.save(update_fields=["status", "updated_at"])
        return _touch(check)
    if not reason.strip():
        raise errors.ValidationError(
            "Pick a reason for the void.", fields={"reason": ["A reason is required."]}
        )
    approver = accounts.authorize(
        location=check.location,
        actor=actor,
        action=perms.ORDERS_VOID_SENT_ITEM,
        approval_token=approval_token,
    )
    before = {
        "status": item.status,
        "quantity": item.quantity,
        "line_total": int(item.line_total),
        "check_total": int(check.total),
    }
    item.status = ItemStatus.VOIDED
    item.voided_at = timezone.now()
    item.void_reason = reason[:80]
    item.void_was_made = was_made
    item.save(update_fields=["status", "voided_at", "void_reason", "void_was_made", "updated_at"])
    _touch(check)
    audit.record(
        organization_id=check.organization_id,
        location_id=check.location_id,
        actor_id=_actor_id(actor),
        action="orders.item_voided",
        object_type="order_item",
        object_id=str(item.id),
        before=before,
        after={
            "status": item.status,
            "check_total": int(check.total),
            "approved_by": approver.pk,
            "was_made": was_made,
            "name": item.name,
        },
        reason=reason,
    )
    publish(
        OrderItemVoided(
            organization_id=check.organization_id,
            location_id=check.location_id,
            check_id=check.id,
            item_id=item.id,
            was_sent=True,
            actor_id=_actor_id(actor),
            approved_by_id=approver.pk,
            reason=reason,
        )
    )
    if was_made is False:
        from . import tasks

        location_id, item_id = str(check.location_id), str(item.id)
        transaction.on_commit(lambda: tasks.reverse_inventory.delay(location_id, item_id))
    return check


# --- Discounts and comps (POS-05) --------------------------------------------------------------


@transaction.atomic
def apply_discount(
    *,
    check: Check,
    actor: Any,
    discount_id: UUID | None = None,
    kind: str | None = None,
    value: int | None = None,
    name: str = "",
    item_id: UUID | None = None,
    comp: bool = False,
    reason: str = "",
    approval_token: str | None = None,
    authorized_by: Any = None,
) -> Check:
    """Apply a configured discount, a custom one, or a comp to the check or one item.

    ``authorized_by`` is for a higher domain that already enforced its own approval rule (e.g.
    loyalty reward redemption, GST-03): that person is recorded as the approver and the
    discount permission check is skipped. Never pass a value taken from a request.

    Comps always need ``orders.comp``. Discounts need ``orders.discount`` unless they are a
    percentage within the location's no-approval limit and not flagged as requiring approval.
    Anyone without the permission can still proceed with a manager approval token.
    """
    check = _lock(check)
    _require_open(check)
    location = check.location
    configured = None
    if discount_id is not None:
        configured = selectors.get_discount(location.organization, discount_id)
        kind, value, name = configured.kind, configured.value, configured.name
    if comp:
        kind, value, name = DiscountKind.PERCENT, 10_000, name or "Comp"
    if kind not in DiscountKind.values or value is None or value <= 0:
        raise errors.ValidationError(fields={"value": ["Enter a discount."]})
    if kind == DiscountKind.PERCENT and value > 10_000:
        raise errors.ValidationError(fields={"value": ["At most 100%."]})
    order_item = None
    if item_id is not None:
        order_item = selectors.get_item(location, item_id)
        if order_item.check_ref_id != check.id or order_item.status not in ACTIVE_ITEM_STATUSES:
            raise errors.ValidationError(fields={"item_id": ["That item is not on this check."]})
    if (comp or configured is None) and not reason.strip():
        raise errors.ValidationError(fields={"reason": ["A reason is required."]})
    if comp:
        action = perms.ORDERS_COMP
    else:
        limit = selectors.order_settings(location).discount_limit_without_approval_bp
        within = (
            kind == DiscountKind.PERCENT
            and value <= limit
            and not (configured and configured.requires_approval)
        )
        action = perms.ORDERS_CREATE if within else perms.ORDERS_DISCOUNT
    if authorized_by is not None:
        approver = authorized_by
    else:
        approver = accounts.authorize(
            location=location, actor=actor, action=action, approval_token=approval_token
        )
    before_total = int(check.total)
    applied = AppliedDiscount.objects.create(
        organization_id=check.organization_id,
        check_ref=check,
        order_item=order_item,
        discount=configured,
        name=(name or "Discount")[:80],
        kind=kind,
        value=value,
        is_comp=comp,
        reason=reason[:80],
        approved_by=approver if approver.pk != _actor_id(actor) else None,
        created_by=actor if getattr(actor, "pk", None) else None,
    )
    _touch(check)
    applied.refresh_from_db(fields=["amount"])
    audit.record(
        organization_id=check.organization_id,
        location_id=check.location_id,
        actor_id=_actor_id(actor),
        action="orders.comp_applied" if comp else "orders.discount_applied",
        object_type="check",
        object_id=str(check.id),
        before={"total": before_total},
        after={
            "total": int(check.total),
            "discount": applied.name,
            "kind": kind,
            "value": value,
            "amount": int(applied.amount),
            "item_id": str(item_id) if item_id else None,
            "approved_by": approver.pk,
        },
        reason=reason,
    )
    return check


@transaction.atomic
def remove_discount(*, check: Check, applied_id: UUID | str, actor: Any) -> Check:
    check = _lock(check)
    _require_open(check)
    applied = AppliedDiscount.objects.filter(check_ref=check, pk=applied_id).first()
    if applied is None:
        raise errors.NotFound()
    if applied.removed_at is None:
        applied.removed_at = timezone.now()
        applied.save(update_fields=["removed_at", "updated_at"])
        audit.record(
            organization_id=check.organization_id,
            location_id=check.location_id,
            actor_id=_actor_id(actor),
            action="orders.discount_removed",
            object_type="check",
            object_id=str(check.id),
            before={"discount": applied.name, "amount": int(applied.amount)},
        )
    return _touch(check)


# --- Moving things around (POS-02) -------------------------------------------------------------


def _lock_pair(a: Check, b: Check) -> tuple[Check, Check]:
    if a.pk == b.pk:
        raise errors.ValidationError("Pick a different check.", code="same_check")
    locked = {c.pk: c for c in Check.objects.select_for_update().filter(pk__in=[a.pk, b.pk])}
    first, second = locked[a.pk], locked[b.pk]
    _require_open(first)
    _require_open(second)
    if first.location_id != second.location_id:
        raise errors.NotFound()
    if first.paid_total or second.paid_total:
        raise errors.InvalidTransition(
            "A check with payments cannot be changed this way.", code="check_has_payments"
        )
    return first, second


@transaction.atomic
def transfer_items(
    *, source: Check, target: Check, item_ids: list[UUID], actor: Any = None
) -> Check:
    source, target = _lock_pair(source, target)
    moved = OrderItem.objects.filter(
        check_ref=source, pk__in=item_ids, status__in=ACTIVE_ITEM_STATUSES
    )
    if moved.count() != len(set(item_ids)):
        raise errors.ValidationError(fields={"item_ids": ["Some items are not on this check."]})
    AppliedDiscount.objects.filter(order_item__in=moved).update(check_ref=target)
    moved.update(check_ref=target, updated_at=timezone.now())
    _touch(source)
    return _touch(target)


@transaction.atomic
def merge_checks(*, into: Check, other: Check, actor: Any = None) -> Check:
    """Move every line and discount of ``other`` onto ``into`` and void the empty one."""
    into, other = _lock_pair(into, other)
    OrderItem.objects.filter(check_ref=other).update(check_ref=into, updated_at=timezone.now())
    AppliedDiscount.objects.filter(check_ref=other).update(check_ref=into)
    into.covers += other.covers
    into.save(update_fields=["covers", "updated_at"])
    other.status = CheckStatus.VOIDED
    other.closed_at = timezone.now()
    other.notes = f"Merged into #{into.number}"
    other.save(update_fields=["status", "closed_at", "notes", "updated_at"])
    _touch(other)
    if other.seating_id and into.seating_id and other.seating_id != into.seating_id:
        floor.merge_seatings(
            location=into.location, into_id=into.seating_id, from_id=other.seating_id
        )
    return _touch(into)


@transaction.atomic
def transfer_check(*, check: Check, server_id: int, actor: Any) -> Check:
    check = _lock(check)
    _require_open(check)
    server = accounts_selectors.get_staff_member(check.location, server_id)
    before = check.server_id
    check.server = server
    check.save(update_fields=["server", "updated_at"])
    if check.seating_id:
        floor.set_server(seating_id=check.seating_id, location=check.location, server_id=server.pk)
    audit.record(
        organization_id=check.organization_id,
        location_id=check.location_id,
        actor_id=_actor_id(actor),
        action="orders.check_transferred",
        object_type="check",
        object_id=str(check.id),
        before={"server": before},
        after={"server": server.pk},
    )
    return _touch(check)


# --- Printing, paying and closing --------------------------------------------------------------


@transaction.atomic
def print_check(*, check: Check) -> Check:
    check = _lock(check)
    _require_open(check)
    check.printed_at = timezone.now()
    check.save(update_fields=["printed_at", "updated_at"])
    if check.seating_id:
        floor.set_seating_status(
            seating_id=check.seating_id, location=check.location, status="check_dropped"
        )
    return _touch(check)


@transaction.atomic
def apply_payment(
    *, check: Check, amount: int, tip: int = 0, confirmed_by_gateway: bool = False
) -> Check:
    """Called by payments when a payment succeeds (positive) or is refunded (negative).

    Payments may not exceed the balance due; tips are tracked separately. Money the card gateway
    already captured is always recorded (``confirmed_by_gateway``) even if the check changed in
    the meantime: the check then shows a negative balance and needs a refund before it can close.
    """
    check = _lock(check)
    if not isinstance(amount, int) or not isinstance(tip, int):
        raise TypeError("Money must be integer minor units.")
    if amount > 0 and not confirmed_by_gateway:
        _require_open(check)
        if amount > check.balance_due:
            raise errors.BusinessRuleViolation(
                "That is more than the balance due.", code="overpayment"
            )
    new_paid = int(check.paid_total) + amount
    if new_paid < 0 or int(check.tip_total) + tip < 0:
        raise errors.BusinessRuleViolation("Refund exceeds what was paid.", code="over_refund")
    check.paid_total = new_paid
    check.tip_total = int(check.tip_total) + tip
    check.save(update_fields=["paid_total", "tip_total", "updated_at"])
    if check.seating_id and check.status == CheckStatus.OPEN and check.balance_due == 0:
        floor.set_seating_status(
            seating_id=check.seating_id, location=check.location, status="paid"
        )
    return _touch(check)


@transaction.atomic
def close_check(*, check: Check, actor: Any) -> Check:
    """Close a fully paid check (POS-04 AC: payments sum to the total, enforced here).

    Counter checks send any unsent items now (paid before sent, J-02).
    """
    check = _lock(check)
    if check.status == CheckStatus.CLOSED:
        return check
    _require_open(check)
    price_check(check)
    if int(check.paid_total) != int(check.total):
        raise errors.BusinessRuleViolation(
            "Payments must equal the check total before it can close.",
            code="balance_due",
            fields={"balance_due": [str(check.balance_due)]},
        )
    pending = list(
        OrderItem.objects.select_for_update().filter(
            check_ref=check, status__in=(ItemStatus.UNSENT, ItemStatus.HELD)
        )
    )
    if pending:
        if check.mode != CheckMode.COUNTER:
            raise errors.BusinessRuleViolation(
                "Send or remove the unsent items first.", code="unsent_items"
            )
        _release(check, pending)
    check.status = CheckStatus.CLOSED
    check.closed_at = timezone.now()
    check.save(update_fields=["status", "closed_at", "updated_at"])
    _touch(check)
    if check.seating_id:
        still_open = (
            Check.objects.filter(seating_id=check.seating_id, status=CheckStatus.OPEN)
            .exclude(pk=check.pk)
            .exists()
        )
        if not still_open:
            spend = sum(
                int(t)
                for t in Check.objects.filter(
                    seating_id=check.seating_id, status=CheckStatus.CLOSED
                ).values_list("total", flat=True)
            )
            floor.close_seating(seating_id=check.seating_id, location=check.location, spend=spend)
    elif check.guest_id:
        guests.record_visit(
            guest_id=check.guest_id,
            location=check.location,
            source="check",
            source_id=str(check.id),
            visited_at=check.opened_at,
            covers=check.covers,
            spend=int(check.total),
        )
    publish(
        CheckClosed(
            organization_id=check.organization_id,
            location_id=check.location_id,
            check_id=check.id,
            total=int(check.total),
            server_id=check.server_id,
        )
    )
    return check


@transaction.atomic
def reopen_check(
    *, check: Check, actor: Any, reason: str, approval_token: str | None = None
) -> Check:
    check = _lock(check)
    if check.status != CheckStatus.CLOSED:
        raise errors.InvalidTransition("Only closed checks can be reopened.", code="not_closed")
    if not reason.strip():
        raise errors.ValidationError(fields={"reason": ["A reason is required."]})
    approver = accounts.authorize(
        location=check.location,
        actor=actor,
        action=perms.ORDERS_REOPEN,
        approval_token=approval_token,
    )
    check.status = CheckStatus.OPEN
    check.closed_at = None
    check.save(update_fields=["status", "closed_at", "updated_at"])
    audit.record(
        organization_id=check.organization_id,
        location_id=check.location_id,
        actor_id=_actor_id(actor),
        action="orders.check_reopened",
        object_type="check",
        object_id=str(check.id),
        before={"status": CheckStatus.CLOSED, "total": int(check.total)},
        after={"status": CheckStatus.OPEN, "approved_by": approver.pk},
        reason=reason,
    )
    publish(
        CheckReopened(
            organization_id=check.organization_id,
            location_id=check.location_id,
            check_id=check.id,
        )
    )
    return _touch(check)


@transaction.atomic
def void_check(
    *, check: Check, actor: Any, reason: str, approval_token: str | None = None
) -> Check:
    """Void an open check with no payments. Needs approval once anything was sent."""
    check = _lock(check)
    _require_open(check)
    if check.paid_total:
        raise errors.InvalidTransition(
            "Refund the payments before voiding this check.", code="check_has_payments"
        )
    sent = OrderItem.objects.filter(check_ref=check, status=ItemStatus.SENT).exists()
    approver = actor
    if sent:
        if not reason.strip():
            raise errors.ValidationError(fields={"reason": ["A reason is required."]})
        approver = accounts.authorize(
            location=check.location,
            actor=actor,
            action=perms.ORDERS_VOID_SENT_ITEM,
            approval_token=approval_token,
        )
    before_total = int(check.total)
    check.status = CheckStatus.VOIDED
    check.closed_at = timezone.now()
    check.save(update_fields=["status", "closed_at", "updated_at"])
    if sent:
        audit.record(
            organization_id=check.organization_id,
            location_id=check.location_id,
            actor_id=_actor_id(actor),
            action="orders.check_voided",
            object_type="check",
            object_id=str(check.id),
            before={"status": CheckStatus.OPEN, "total": before_total},
            after={"status": CheckStatus.VOIDED, "approved_by": getattr(approver, "pk", None)},
            reason=reason,
        )
    if (
        check.seating_id
        and not Check.objects.filter(seating_id=check.seating_id, status=CheckStatus.OPEN).exists()
    ):
        floor.close_seating(seating_id=check.seating_id, location=check.location, spend=0)
    _touch(check)
    publish(
        CheckVoided(
            organization_id=check.organization_id,
            location_id=check.location_id,
            check_id=check.id,
        )
    )
    return check


# --- Configuration -----------------------------------------------------------------------------


@transaction.atomic
def save_discount(
    *, organization: Any, data: dict[str, Any], discount: Any = None, actor: Any = None
) -> Any:
    from .models import Discount

    target = discount or Discount(organization=organization, created_by=actor)
    for key in ("name", "kind", "value", "applies_to", "requires_approval", "is_active"):
        if key in data:
            setattr(target, key, data[key])
    if target.kind == DiscountKind.PERCENT and target.value > 10_000:
        raise errors.ValidationError(fields={"value": ["At most 100%."]})
    target.save()
    return target


@transaction.atomic
def save_reason_code(
    *, organization: Any, data: dict[str, Any], reason: Any = None, actor: Any = None
) -> Any:
    from .models import ReasonCode

    target = reason or ReasonCode(organization=organization, created_by=actor)
    for key in ("kind", "label", "is_active"):
        if key in data:
            setattr(target, key, data[key])
    target.save()
    return target
