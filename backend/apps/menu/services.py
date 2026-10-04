from __future__ import annotations

from datetime import time
from typing import Any
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.core import errors, realtime
from apps.core.events import publish

from . import selectors
from .events import ItemAvailabilityChanged
from .models import (
    Category,
    Item,
    ItemLocation,
    ItemModifierGroup,
    LocationTaxRate,
    Menu,
    MenuAvailability,
    MenuLocation,
    ModifierGroup,
    ModifierOption,
    TaxCategory,
)

ITEM_FIELDS = {
    "name",
    "description",
    "price",
    "image_url",
    "allergens",
    "dietary_tags",
    "station",
    "course",
    "sort_order",
    "is_active",
}


def _set_fields(obj: Any, data: dict[str, Any], allowed: set[str]) -> list[str]:
    changed = []
    for key, value in data.items():
        if key in allowed and getattr(obj, key) != value:
            setattr(obj, key, value)
            changed.append(key)
    return changed


def _check_price(value: Any, field: str = "price") -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise errors.ValidationError(fields={field: ["Price must be zero or more, in cents."]})


# --- Menus and availability (MNU-01) -------------------------------------------------------------


@transaction.atomic
def create_menu(*, organization: Any, name: str, sort_order: int = 0, actor: Any = None) -> Menu:
    return Menu.objects.create(
        organization=organization, name=name, sort_order=sort_order, created_by=actor
    )


@transaction.atomic
def update_menu(*, menu: Menu, data: dict[str, Any]) -> Menu:
    if _set_fields(menu, data, {"name", "sort_order"}):
        menu.save()
    return menu


@transaction.atomic
def archive(*, obj: Any) -> Any:
    obj.archived_at = timezone.now()
    obj.save(update_fields=["archived_at", "updated_at"])
    return obj


@transaction.atomic
def set_menu_availability(
    *, menu: Menu, location: Any, offered: bool, windows: list[dict[str, Any]], actor: Any = None
) -> None:
    """Whether ``menu`` is offered at ``location`` and in which weekly windows (empty = all day)."""
    for w in windows:
        if not 0 <= int(w["weekday"]) <= 6:
            raise errors.ValidationError(fields={"windows": ["Weekday must be 0 (Monday) to 6."]})
        if w["start_time"] == w["end_time"]:
            raise errors.ValidationError(fields={"windows": ["Start and end times must differ."]})
    MenuAvailability.objects.filter(menu=menu, location=location).delete()
    if not offered:
        MenuLocation.objects.filter(menu=menu, location=location).delete()
        return
    MenuLocation.objects.get_or_create(
        menu=menu,
        location=location,
        defaults={"organization_id": menu.organization_id, "created_by": actor},
    )
    MenuAvailability.objects.bulk_create(
        MenuAvailability(
            organization_id=menu.organization_id,
            menu=menu,
            location=location,
            weekday=int(w["weekday"]),
            start_time=w["start_time"],
            end_time=w["end_time"],
            created_by=actor,
        )
        for w in windows
    )


# --- Categories ----------------------------------------------------------------------------------


@transaction.atomic
def create_category(
    *,
    organization: Any,
    menu_id: UUID,
    name: str,
    sort_order: int = 0,
    color_index: int = 0,
    actor: Any = None,
) -> Category:
    menu = selectors.get_menu(organization, menu_id)
    return Category.objects.create(
        organization=organization,
        menu=menu,
        name=name,
        sort_order=sort_order,
        color_index=color_index % 12,
        created_by=actor,
    )


@transaction.atomic
def update_category(*, category: Category, data: dict[str, Any]) -> Category:
    if "menu_id" in data:
        category.menu = selectors.get_menu(category.organization, data.pop("menu_id"))
    if "color_index" in data:
        data["color_index"] = int(data["color_index"]) % 12
    _set_fields(category, data, {"name", "sort_order", "color_index"})
    category.save()
    return category


# --- Items (MNU-02) ------------------------------------------------------------------------------


@transaction.atomic
def create_item(*, organization: Any, data: dict[str, Any], actor: Any = None) -> Item:
    _check_price(data.get("price"))
    category = selectors.get_category(organization, data.pop("category_id"))
    tax_category = (
        selectors.get_tax_category(organization, tid)
        if (tid := data.pop("tax_category_id", None))
        else None
    )
    group_ids = data.pop("modifier_group_ids", None)
    item = Item(
        organization=organization, category=category, tax_category=tax_category, created_by=actor
    )
    _set_fields(item, data, ITEM_FIELDS)
    item.save()
    if group_ids is not None:
        _set_item_groups(item, group_ids)
    return item


@transaction.atomic
def update_item(*, item: Item, data: dict[str, Any], actor: Any = None) -> Item:
    org = item.organization
    before_price = int(item.price)
    if "price" in data:
        _check_price(data["price"])
    if "category_id" in data:
        item.category = selectors.get_category(org, data.pop("category_id"))
    if "tax_category_id" in data:
        tid = data.pop("tax_category_id")
        item.tax_category = selectors.get_tax_category(org, tid) if tid else None
    group_ids = data.pop("modifier_group_ids", None)
    _set_fields(item, data, ITEM_FIELDS)
    item.save()
    if group_ids is not None:
        _set_item_groups(item, group_ids)
    if int(item.price) != before_price:
        audit.record(
            organization_id=org.id,
            actor_id=getattr(actor, "pk", None),
            action="menu.price_changed",
            object_type="item",
            object_id=str(item.id),
            before={"price": before_price},
            after={"price": int(item.price)},
        )
    return item


def _set_item_groups(item: Item, group_ids: list[UUID]) -> None:
    groups = {
        g.id: g for g in selectors.modifier_groups(item.organization).filter(pk__in=group_ids)
    }
    if len(groups) != len(set(group_ids)):
        raise errors.ValidationError(fields={"modifier_group_ids": ["Unknown modifier group."]})
    ItemModifierGroup.objects.filter(item=item).delete()
    ItemModifierGroup.objects.bulk_create(
        ItemModifierGroup(
            organization_id=item.organization_id, item=item, group=groups[gid], sort_order=i
        )
        for i, gid in enumerate(dict.fromkeys(group_ids))
    )


@transaction.atomic
def set_location_price(
    *, item: Item, location: Any, price: int | None, actor: Any = None
) -> ItemLocation:
    if price is not None:
        _check_price(price, "price_override")
    settings, _ = ItemLocation.objects.select_for_update().get_or_create(
        item=item, location=location, defaults={"organization_id": item.organization_id}
    )
    before = settings.price_override
    settings.price_override = price
    settings.save()
    if before != price:
        audit.record(
            organization_id=item.organization_id,
            location_id=location.id,
            actor_id=getattr(actor, "pk", None),
            action="menu.price_changed",
            object_type="item",
            object_id=str(item.id),
            before={"price_override": before},
            after={"price_override": price},
        )
    return settings


# --- 86 list (MNU-05) ----------------------------------------------------------------------------


@transaction.atomic
def set_86(
    *, item: Item, location: Any, is_86d: bool, reason: str = "manual", actor: Any = None
) -> ItemLocation:
    settings, _ = ItemLocation.objects.select_for_update().get_or_create(
        item=item, location=location, defaults={"organization_id": item.organization_id}
    )
    if settings.is_86d == is_86d:
        return settings
    settings.is_86d = is_86d
    settings.eighty_sixed_at = timezone.now() if is_86d else None
    settings.eighty_six_reason = reason if is_86d else ""
    settings.save()
    publish(
        ItemAvailabilityChanged(
            organization_id=item.organization_id,
            location_id=location.id,
            item_id=item.id,
            is_86d=is_86d,
            reason=reason,
        )
    )
    # POS screens grey the item out live (Architecture §7.4: pos topic, menu.86_changed).
    realtime.broadcast(
        location.id,
        "pos",
        "menu.86_changed",
        {"item_id": str(item.id), "is_86d": is_86d},
    )
    return settings


# --- Modifiers (MNU-03) --------------------------------------------------------------------------


def _validate_group_limits(min_select: int, max_select: int) -> None:
    if max_select and min_select > max_select:
        raise errors.ValidationError(fields={"min_select": ["Minimum cannot exceed maximum."]})


@transaction.atomic
def save_modifier_group(
    *,
    organization: Any,
    data: dict[str, Any],
    group: ModifierGroup | None = None,
    actor: Any = None,
) -> ModifierGroup:
    """Create or replace a modifier group and its options.

    ``data["options"]`` is the full option list; options with an ``id`` are updated, others are
    created, and missing ones are deactivated (kept for order history).
    """
    min_select = int(data.get("min_select", group.min_select if group else 0))
    max_select = int(data.get("max_select", group.max_select if group else 1))
    _validate_group_limits(min_select, max_select)
    if group is None:
        group = ModifierGroup(organization=organization, created_by=actor)
    group.name = data.get("name", group.name)
    group.min_select = min_select
    group.max_select = max_select
    group.save()
    if "options" not in data:
        return group
    keep: list[UUID] = []
    existing = {o.id: o for o in group.options.all()}
    for i, opt in enumerate(data["options"]):
        if not isinstance(opt.get("price_delta", 0), int):
            raise errors.ValidationError(fields={"options": ["Price delta must be whole cents."]})
        option = existing.get(opt["id"]) if opt.get("id") else None
        if opt.get("id") and option is None:
            raise errors.ValidationError(fields={"options": ["Unknown option."]})
        if option is None:
            option = ModifierOption(organization=organization, group=group, created_by=actor)
        option.name = opt["name"]
        option.price_delta = int(opt.get("price_delta", 0))
        option.sort_order = i
        option.is_active = True
        option.save()
        child_ids = opt.get("child_group_ids") or []
        if child_ids:
            if group.id in child_ids:
                raise errors.ValidationError(fields={"options": ["A group cannot open itself."]})
            children = list(selectors.modifier_groups(organization).filter(pk__in=child_ids))
            if len(children) != len(set(child_ids)):
                raise errors.ValidationError(fields={"options": ["Unknown child group."]})
            # One level of nesting only: a child group's options may not open further groups.
            if ModifierOption.objects.filter(
                group__in=children, child_groups__isnull=False
            ).exists():
                raise errors.ValidationError(fields={"options": ["Modifiers nest only one level."]})
            option.child_groups.set(children)
        else:
            option.child_groups.clear()
        keep.append(option.id)
    group.options.exclude(pk__in=keep).update(is_active=False)
    return group


# --- Taxes (POS-06) ------------------------------------------------------------------------------


@transaction.atomic
def save_tax_category(
    *,
    organization: Any,
    location: Any,
    name: str,
    rate_bp: int,
    tax_category: TaxCategory | None = None,
    actor: Any = None,
) -> TaxCategory:
    if not 0 <= rate_bp <= 10_000:
        raise errors.ValidationError(fields={"rate_bp": ["Rate must be between 0 and 100%."]})
    if tax_category is None:
        tax_category = TaxCategory.objects.create(
            organization=organization, name=name, created_by=actor
        )
    elif tax_category.name != name:
        tax_category.name = name
        tax_category.save()
    rate, _ = LocationTaxRate.objects.get_or_create(
        location=location,
        tax_category=tax_category,
        defaults={"organization_id": organization.id, "rate_bp": rate_bp},
    )
    if rate.rate_bp != rate_bp:
        audit.record(
            organization_id=organization.id,
            location_id=location.id,
            actor_id=getattr(actor, "pk", None),
            action="menu.tax_rate_changed",
            object_type="tax_category",
            object_id=str(tax_category.id),
            before={"rate_bp": rate.rate_bp},
            after={"rate_bp": rate_bp},
        )
        rate.rate_bp = rate_bp
        rate.save()
    return tax_category


def window(weekday: int, start: str, end: str) -> dict[str, Any]:
    """Convenience for seeds/tests: ``window(0, "11:00", "15:00")``."""
    return {
        "weekday": weekday,
        "start_time": time.fromisoformat(start),
        "end_time": time.fromisoformat(end),
    }
