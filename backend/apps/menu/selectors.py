"""Read side of the menu: the POS catalog, effective prices and tax rates, modifier validation."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db.models import Prefetch, QuerySet

from apps.core import errors
from apps.core.lookups import get_or_404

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
    StationKey,
    TaxCategory,
)

# --- Plain queries -------------------------------------------------------------------------------


def menus(org: Any) -> QuerySet[Menu]:
    return Menu.objects.filter(organization=org, archived_at__isnull=True).order_by(
        "sort_order", "name"
    )


def get_menu(org: Any, menu_id: UUID | str) -> Menu:
    return get_or_404(Menu.objects.filter(organization=org, archived_at__isnull=True), menu_id)


def categories(org: Any, *, menu_id: UUID | str | None = None) -> QuerySet[Category]:
    qs = Category.objects.filter(organization=org, archived_at__isnull=True)
    if menu_id:
        qs = qs.filter(menu_id=menu_id)
    return qs.order_by("menu__sort_order", "sort_order", "name")


def get_category(org: Any, category_id: UUID | str) -> Category:
    return get_or_404(
        Category.objects.filter(organization=org, archived_at__isnull=True), category_id
    )


def items(org: Any, *, category_id: UUID | str | None = None) -> QuerySet[Item]:
    qs = Item.objects.filter(organization=org, archived_at__isnull=True).select_related(
        "category", "tax_category"
    )
    if category_id:
        qs = qs.filter(category_id=category_id)
    return qs.prefetch_related("modifier_links").order_by(
        "category__sort_order", "sort_order", "name"
    )


def get_item(org: Any, item_id: UUID | str) -> Item:
    return get_or_404(items(org), item_id)


def modifier_groups(org: Any) -> QuerySet[ModifierGroup]:
    return (
        ModifierGroup.objects.filter(organization=org, archived_at__isnull=True)
        .prefetch_related(
            Prefetch(
                "options",
                queryset=ModifierOption.objects.filter(is_active=True)
                .prefetch_related("child_groups")
                .order_by("sort_order", "name"),
            )
        )
        .order_by("name")
    )


def get_modifier_group(org: Any, group_id: UUID | str) -> ModifierGroup:
    return get_or_404(modifier_groups(org), group_id)


def tax_categories(org: Any) -> QuerySet[TaxCategory]:
    return TaxCategory.objects.filter(organization=org, archived_at__isnull=True).order_by("name")


def get_tax_category(org: Any, tax_category_id: UUID | str) -> TaxCategory:
    return get_or_404(tax_categories(org), tax_category_id)


def tax_rates_for_location(location: Any) -> dict[UUID, int]:
    return dict(
        LocationTaxRate.objects.filter(location=location).values_list("tax_category_id", "rate_bp")
    )


def item_settings_for_location(
    location: Any, item_ids: Iterable[UUID] | None = None
) -> dict[UUID, ItemLocation]:
    qs = ItemLocation.objects.filter(location=location)
    if item_ids is not None:
        qs = qs.filter(item_id__in=list(item_ids))
    return {s.item_id: s for s in qs}


def eighty_six_list(location: Any) -> QuerySet[ItemLocation]:
    return (
        ItemLocation.objects.filter(location=location, is_86d=True)
        .select_related("item")
        .order_by("eighty_sixed_at")
    )


# --- Effective values per location ---------------------------------------------------------------


def effective_price(item: Item, settings: ItemLocation | None) -> int:
    if settings is not None and settings.price_override is not None:
        return int(settings.price_override)
    return int(item.price)


def menu_is_available(menu_windows: list[MenuAvailability], at_local: datetime) -> bool:
    """No windows means all day. Windows may cross midnight (end earlier than start)."""
    if not menu_windows:
        return True
    weekday = at_local.weekday()
    now = at_local.time()
    for w in menu_windows:
        if w.start_time <= w.end_time:
            if w.weekday == weekday and w.start_time <= now < w.end_time:
                return True
        else:  # crosses midnight
            if (w.weekday == weekday and now >= w.start_time) or (
                (w.weekday + 1) % 7 == weekday and now < w.end_time
            ):
                return True
    return False


# --- POS catalog ---------------------------------------------------------------------------------


@dataclass
class CatalogOption:
    id: UUID
    name: str
    price_delta: int
    child_group_ids: list[UUID]


@dataclass
class CatalogGroup:
    id: UUID
    name: str
    min_select: int
    max_select: int
    options: list[CatalogOption]


@dataclass
class CatalogItem:
    id: UUID
    category_id: UUID
    name: str
    description: str
    price: int
    tax_rate_bp: int
    is_86d: bool
    allergens: list[str]
    dietary_tags: list[str]
    station: str
    course: str
    image_url: str
    modifier_group_ids: list[UUID]


@dataclass
class CatalogCategory:
    id: UUID
    menu_id: UUID
    name: str
    color_index: int


@dataclass
class CatalogMenu:
    id: UUID
    name: str
    available_now: bool


@dataclass
class Catalog:
    currency: str
    menus: list[CatalogMenu] = field(default_factory=list)
    categories: list[CatalogCategory] = field(default_factory=list)
    items: list[CatalogItem] = field(default_factory=list)
    modifier_groups: list[CatalogGroup] = field(default_factory=list)


def catalog_for_location(location: Any, *, at: datetime) -> Catalog:
    """Everything the POS needs in one read (menus offered at this location, with availability)."""
    org = location.organization
    menu_ids = list(
        MenuLocation.objects.filter(location=location).values_list("menu_id", flat=True)
    )
    menu_qs = menus(org).filter(pk__in=menu_ids)
    windows: dict[UUID, list[MenuAvailability]] = {}
    for w in MenuAvailability.objects.filter(location=location, menu_id__in=menu_ids):
        windows.setdefault(w.menu_id, []).append(w)
    at_local = at.astimezone(ZoneInfo(location.timezone))
    catalog = Catalog(currency=location.currency)
    for m in menu_qs:
        catalog.menus.append(
            CatalogMenu(
                id=m.id,
                name=m.name,
                available_now=menu_is_available(windows.get(m.id, []), at_local),
            )
        )
    cats = list(categories(org).filter(menu_id__in=menu_ids))
    catalog.categories = [
        CatalogCategory(id=c.id, menu_id=c.menu_id, name=c.name, color_index=c.color_index)
        for c in cats
    ]
    item_qs = list(items(org).filter(category__in=cats, is_active=True))
    settings_by_item = item_settings_for_location(location, [i.id for i in item_qs])
    rates = tax_rates_for_location(location)
    links: dict[UUID, list[UUID]] = {}
    for link in ItemModifierGroup.objects.filter(item__in=item_qs).order_by("sort_order"):
        links.setdefault(link.item_id, []).append(link.group_id)
    for i in item_qs:
        s = settings_by_item.get(i.id)
        catalog.items.append(
            CatalogItem(
                id=i.id,
                category_id=i.category_id,
                name=i.name,
                description=i.description,
                price=effective_price(i, s),
                tax_rate_bp=rates.get(i.tax_category_id, 0) if i.tax_category_id else 0,
                is_86d=bool(s and s.is_86d),
                allergens=list(i.allergens),
                dietary_tags=list(i.dietary_tags),
                station=i.station,
                course=i.course,
                image_url=i.image_url,
                modifier_group_ids=links.get(i.id, []),
            )
        )
    used_group_ids = {g for ids in links.values() for g in ids}
    groups = list(modifier_groups(org))
    # Include child groups reachable from used groups (one level).
    for g in groups:
        if g.id in used_group_ids:
            for o in g.options.all():
                used_group_ids.update(c.id for c in o.child_groups.all())
    for g in groups:
        if g.id not in used_group_ids:
            continue
        catalog.modifier_groups.append(
            CatalogGroup(
                id=g.id,
                name=g.name,
                min_select=g.min_select,
                max_select=g.max_select,
                options=[
                    CatalogOption(
                        id=o.id,
                        name=o.name,
                        price_delta=int(o.price_delta),
                        child_group_ids=[c.id for c in o.child_groups.all()],
                    )
                    for o in g.options.all()
                ],
            )
        )
    return catalog


# --- Modifier validation (MNU-03) ----------------------------------------------------------------


@dataclass(frozen=True)
class ChosenModifier:
    option_id: UUID
    group_id: UUID
    name: str
    price_delta: int
    parent_option_id: UUID | None


def resolve_modifiers(item: Item, selections: list[dict[str, Any]]) -> list[ChosenModifier]:
    """Validate a modifier selection for ``item`` and return the chosen options.

    ``selections`` is ``[{"option_id": ..., "children": [{"option_id": ...}]}]``. Every group on
    the item (and every child group opened by a chosen option) must satisfy min/max.
    Raises ``ValidationError(code="modifiers_invalid")`` naming the first unsatisfied group.
    """
    groups = {
        g.id: g
        for g in modifier_groups(item.organization).filter(pk__in=_reachable_group_ids(item))
    }
    options = {o.id: o for g in groups.values() for o in g.options.all()}
    chosen: list[ChosenModifier] = []

    def check_level(
        group_ids: list[UUID], picks: list[dict[str, Any]], parent: UUID | None
    ) -> None:
        by_group: dict[UUID, list[ModifierOption]] = {gid: [] for gid in group_ids}
        for pick in picks:
            try:
                option = options[UUID(str(pick.get("option_id")))]
            except (KeyError, ValueError):
                raise errors.ValidationError(
                    "One of the chosen options is not available for this item.",
                    code="modifiers_invalid",
                ) from None
            if option.group_id not in by_group:
                raise errors.ValidationError(
                    "One of the chosen options is not available for this item.",
                    code="modifiers_invalid",
                )
            by_group[option.group_id].append(option)
            chosen.append(
                ChosenModifier(
                    option_id=option.id,
                    group_id=option.group_id,
                    name=option.name,
                    price_delta=int(option.price_delta),
                    parent_option_id=parent,
                )
            )
            child_ids = [c.id for c in option.child_groups.all()]
            children = pick.get("children") or []
            if children and parent is not None:
                raise errors.ValidationError(
                    "Modifiers nest only one level.", code="modifiers_invalid"
                )
            if child_ids or children:
                check_level(child_ids, children, option.id)
        for gid, picked in by_group.items():
            g = groups[gid]
            if len(picked) < g.min_select:
                raise errors.ValidationError(
                    f"Choose {g.min_select} for {g.name}.",
                    code="modifiers_invalid",
                    fields={"modifiers": [g.name]},
                )
            if g.max_select and len(picked) > g.max_select:
                raise errors.ValidationError(
                    f"Choose at most {g.max_select} for {g.name}.",
                    code="modifiers_invalid",
                    fields={"modifiers": [g.name]},
                )

    top = [link.group_id for link in item.modifier_links.all() if link.group_id in groups]
    check_level(top, selections, None)
    return chosen


def _reachable_group_ids(item: Item) -> set[UUID]:
    top = set(item.modifier_links.values_list("group_id", flat=True))
    children = set(
        ModifierOption.objects.filter(group_id__in=top).values_list("child_groups", flat=True)
    )
    return top | {c for c in children if c}


# --- Manager views -------------------------------------------------------------------------------


def menu_rows(location: Any) -> list[dict[str, Any]]:
    """Menus with whether they are offered at ``location`` and their windows there."""
    org = location.organization
    offered = set(MenuLocation.objects.filter(location=location).values_list("menu_id", flat=True))
    windows: dict[UUID, list[MenuAvailability]] = {}
    for w in MenuAvailability.objects.filter(location=location).order_by("weekday", "start_time"):
        windows.setdefault(w.menu_id, []).append(w)
    return [
        {
            "id": m.id,
            "name": m.name,
            "sort_order": m.sort_order,
            "offered_here": m.id in offered,
            "windows": windows.get(m.id, []),
        }
        for m in menus(org)
    ]


def item_rows(location: Any, item_list: list[Item]) -> list[dict[str, Any]]:
    """Items with this location's price override and 86 status."""
    settings_by_item = item_settings_for_location(location, [i.id for i in item_list])
    rows = []
    for i in item_list:
        s = settings_by_item.get(i.id)
        rows.append(
            {
                "id": i.id,
                "category_id": i.category_id,
                "name": i.name,
                "description": i.description,
                "price": int(i.price),
                "price_override": None
                if s is None or s.price_override is None
                else int(s.price_override),
                "effective_price": effective_price(i, s),
                "tax_category_id": i.tax_category_id,
                "image_url": i.image_url,
                "allergens": list(i.allergens),
                "dietary_tags": list(i.dietary_tags),
                "station": i.station,
                "course": i.course,
                "sort_order": i.sort_order,
                "is_active": i.is_active,
                "is_86d": bool(s and s.is_86d),
                "modifier_group_ids": [
                    link.group_id
                    for link in sorted(i.modifier_links.all(), key=lambda link: link.sort_order)
                ],
            }
        )
    return rows


def tax_category_rows(location: Any) -> list[dict[str, Any]]:
    rates = tax_rates_for_location(location)
    return [
        {"id": t.id, "name": t.name, "rate_bp": rates.get(t.id, 0)}
        for t in tax_categories(location.organization)
    ]


def modifier_group_rows(org: Any) -> list[dict[str, Any]]:
    return [
        {
            "id": g.id,
            "name": g.name,
            "min_select": g.min_select,
            "max_select": g.max_select,
            "options": [
                {
                    "id": o.id,
                    "name": o.name,
                    "price_delta": int(o.price_delta),
                    "child_group_ids": [c.id for c in o.child_groups.all()],
                }
                for o in g.options.all()
            ],
        }
        for g in modifier_groups(org)
    ]


def get_modifier_option(org: Any, option_id: UUID | str) -> ModifierOption:
    return get_or_404(ModifierOption.objects.filter(organization=org), option_id)


def allergen_keys() -> list[str]:
    from .models import Allergen

    return [str(v) for v in Allergen.values]


def dietary_keys() -> list[str]:
    from .models import DietaryTag

    return [str(v) for v in DietaryTag.values]


def station_keys() -> list[str]:
    """Kitchen routing keys an item can carry, excluding "none" (KDS-01)."""
    return [key for key in StationKey.values if key != StationKey.NONE]


def item_names(org: Any, item_ids: Iterable[UUID]) -> dict[UUID, str]:
    """Item name per item id (forecasts, prep lists)."""
    return dict(
        Item.objects.filter(organization=org, id__in=list(item_ids)).values_list("id", "name")
    )


def category_names(org: Any, item_ids: Iterable[UUID]) -> dict[UUID, str]:
    """Category name per item id (reporting)."""
    return dict(
        Item.objects.filter(organization=org, id__in=list(item_ids)).values_list(
            "id", "category__name"
        )
    )
