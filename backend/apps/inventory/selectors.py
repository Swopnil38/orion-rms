"""Inventory read side: lookups, recipe usage and plate cost, stock levels, variance reports."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from uuid import UUID

from django.db.models import DecimalField, ExpressionWrapper, F, Prefetch, Q, QuerySet, Sum

from apps.core.lookups import get_or_404
from apps.core.money import round_half_up
from apps.menu import selectors as menu_selectors
from apps.tenancy import selectors as tenancy_selectors

from .models import (
    Ingredient,
    IngredientStock,
    ModifierAdjustment,
    MovementKind,
    PrepTask,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseUnit,
    Recipe,
    RecipeLine,
    StockCount,
    StockMovement,
    StorageZone,
    Supplier,
    Transfer,
    TransferLine,
    WasteEntry,
)

if TYPE_CHECKING:
    from .services import SaleLine

ZERO = Decimal(0)


# --- Lookups -------------------------------------------------------------------------------------


def zones(location: Any) -> QuerySet[StorageZone]:
    return StorageZone.objects.filter(location=location, archived_at__isnull=True).order_by(
        "sort_order", "name"
    )


def get_zone(location: Any, zone_id: UUID | str) -> StorageZone:
    return get_or_404(zones(location), zone_id)


def suppliers(org: Any) -> QuerySet[Supplier]:
    return Supplier.objects.filter(organization=org, archived_at__isnull=True).order_by("name")


def get_supplier(org: Any, supplier_id: UUID | str) -> Supplier:
    return get_or_404(suppliers(org), supplier_id)


def ingredients(org: Any) -> QuerySet[Ingredient]:
    return (
        Ingredient.objects.filter(organization=org, archived_at__isnull=True)
        .select_related("preferred_supplier")
        .prefetch_related("purchase_units")
        .order_by("name")
    )


def get_ingredient(org: Any, ingredient_id: UUID | str) -> Ingredient:
    return get_or_404(ingredients(org), ingredient_id)


def ingredient_by_id(ingredient_id: UUID) -> Ingredient:
    """Internal: an ingredient already known to belong to the caller's organization."""
    return Ingredient.objects.get(pk=ingredient_id)


def get_purchase_unit(ingredient: Ingredient, unit_id: UUID | str) -> PurchaseUnit:
    return get_or_404(PurchaseUnit.objects.filter(ingredient=ingredient), unit_id)


def get_prep_task(location: Any, task_id: UUID | str) -> PrepTask:
    return get_or_404(PrepTask.objects.filter(location=location), task_id)


def prep_tasks(location: Any, business_day: Any) -> QuerySet[PrepTask]:
    return (
        PrepTask.objects.filter(location=location, business_day=business_day)
        .select_related("ingredient", "done_by")
        .order_by("done_at", "created_at")
    )


def get_purchase_order(location: Any, order_id: UUID | str, *, lock: bool = False) -> PurchaseOrder:
    qs = PurchaseOrder.objects.filter(location=location)
    if lock:
        qs = qs.select_for_update()
    return get_or_404(qs.select_related("supplier"), order_id)


def purchase_orders(location: Any, *, status: str | None = None) -> QuerySet[PurchaseOrder]:
    qs = PurchaseOrder.objects.filter(location=location).select_related("supplier")
    if status:
        qs = qs.filter(status=status)
    return qs.prefetch_related(
        Prefetch(
            "lines",
            queryset=PurchaseOrderLine.objects.select_related("ingredient", "purchase_unit"),
        )
    ).order_by("-number")


def get_count(location: Any, count_id: UUID | str) -> StockCount:
    return get_or_404(
        StockCount.objects.filter(location=location).select_related("storage_zone"), count_id
    )


def counts(location: Any) -> QuerySet[StockCount]:
    return (
        StockCount.objects.filter(location=location)
        .select_related("storage_zone")
        .order_by("-created_at")
    )


def recipe_for_item(item: Any) -> Recipe | None:
    return Recipe.objects.filter(item=item).prefetch_related("lines__ingredient").first()


def recipe_for_prep(ingredient: Ingredient) -> Recipe | None:
    return (
        Recipe.objects.filter(prep_ingredient=ingredient)
        .prefetch_related("lines__ingredient")
        .first()
    )


def get_recipe(org: Any, recipe_id: UUID | str) -> Recipe:
    return get_or_404(
        Recipe.objects.filter(organization=org).prefetch_related("lines__ingredient"), recipe_id
    )


# --- Recipe graph --------------------------------------------------------------------------------


def prep_graph(org: Any) -> dict[UUID, list[tuple[UUID, str]]]:
    """prep ingredient id → [(ingredient id, name)] for every prep recipe in the org."""
    graph: dict[UUID, list[tuple[UUID, str]]] = defaultdict(list)
    rows = RecipeLine.objects.filter(
        organization=org, recipe__prep_ingredient__isnull=False
    ).values_list("recipe__prep_ingredient_id", "ingredient_id", "ingredient__name")
    for prep_id, ing_id, name in rows:
        graph[prep_id].append((ing_id, name))
    return graph


def items_using(ingredient: Ingredient) -> list[Any]:
    item_ids = RecipeLine.objects.filter(
        ingredient=ingredient, recipe__item__isnull=False
    ).values_list("recipe__item_id", flat=True)
    return list(menu_selectors.items(ingredient.organization).filter(pk__in=list(item_ids)))


def item_short_ingredients(location: Any, item: Any) -> list[UUID]:
    """Ingredients of ``item``'s recipe that are out of stock at ``location``."""
    ids = RecipeLine.objects.filter(recipe__item=item).values_list("ingredient_id", flat=True)
    return list(
        IngredientStock.objects.filter(
            location=location, ingredient_id__in=list(ids), on_hand__lte=0
        ).values_list("ingredient_id", flat=True)
    )


def usage_for_sale(org: Any, lines: Iterable[SaleLine]) -> dict[tuple[UUID, UUID], Decimal]:
    """(source id, ingredient id) → base-unit quantity to deplete (INV-03).

    Recipe line quantity ÷ yield factor × item quantity, plus modifier adjustments × quantity.
    Prep ingredients are depleted as stock (they were produced in batches), not exploded.
    """
    lines = list(lines)
    recipes: dict[UUID, list[RecipeLine]] = defaultdict(list)
    for rl in RecipeLine.objects.filter(
        organization=org, recipe__item_id__in=[ln.item_id for ln in lines]
    ).select_related("recipe"):
        recipes[rl.recipe.item_id].append(rl)  # type: ignore[index]
    option_ids = {o for ln in lines for o in ln.option_ids}
    adjustments: dict[UUID, list[ModifierAdjustment]] = defaultdict(list)
    for adj in ModifierAdjustment.objects.filter(organization=org, option_id__in=option_ids):
        adjustments[adj.option_id].append(adj)
    usage: dict[tuple[UUID, UUID], Decimal] = defaultdict(Decimal)
    for line in lines:
        for rl in recipes.get(line.item_id, []):
            usage[(line.source_id, rl.ingredient_id)] += (
                rl.quantity / rl.yield_factor * line.quantity
            )
        for option_id in line.option_ids:
            for adj in adjustments.get(option_id, []):
                usage[(line.source_id, adj.ingredient_id)] += adj.quantity * line.quantity
    return dict(usage)


def sale_movements(location: Any, source_id: UUID) -> QuerySet[StockMovement]:
    return StockMovement.objects.filter(
        location=location,
        kind=MovementKind.SALE,
        source_type="order_item",
        source_id=str(source_id),
    ).select_related("ingredient")


# --- Costs (MNU-04 plate cost) -------------------------------------------------------------------


def unit_costs(location: Any) -> dict[UUID, Decimal]:
    return dict(
        IngredientStock.objects.filter(location=location).values_list(
            "ingredient_id", "avg_unit_cost"
        )
    )


@dataclass
class CostLine:
    ingredient_id: UUID
    ingredient_name: str
    quantity: Decimal
    yield_factor: Decimal
    unit_cost: Decimal
    cost: int


@dataclass
class PlateCost:
    total: int
    lines: list[CostLine]


def _ingredient_unit_cost(
    ingredient_id: UUID,
    costs: dict[UUID, Decimal],
    prep_recipes: dict[UUID, Recipe],
    seen: frozenset[UUID] = frozenset(),
) -> Decimal:
    cost = costs.get(ingredient_id, ZERO)
    if cost > 0 or ingredient_id not in prep_recipes or ingredient_id in seen:
        return cost
    recipe = prep_recipes[ingredient_id]
    batch = sum(
        (
            rl.quantity
            / rl.yield_factor
            * _ingredient_unit_cost(rl.ingredient_id, costs, prep_recipes, seen | {ingredient_id})
            for rl in recipe.lines.all()
        ),
        ZERO,
    )
    return batch / recipe.yield_quantity


def plate_cost(location: Any, recipe: Recipe) -> PlateCost:
    """Theoretical cost of one portion (or one batch) from current weighted-average costs. A prep
    ingredient with no stock cost yet is costed from its own recipe."""
    costs = unit_costs(location)
    prep_recipes = {
        r.prep_ingredient_id: r
        for r in Recipe.objects.filter(
            organization_id=recipe.organization_id, prep_ingredient__isnull=False
        ).prefetch_related("lines")
        if r.prep_ingredient_id
    }
    lines = []
    for rl in recipe.lines.all():
        unit_cost = _ingredient_unit_cost(rl.ingredient_id, costs, prep_recipes)
        lines.append(
            CostLine(
                ingredient_id=rl.ingredient_id,
                ingredient_name=rl.ingredient.name,
                quantity=rl.quantity,
                yield_factor=rl.yield_factor,
                unit_cost=unit_cost,
                cost=round_half_up(rl.quantity / rl.yield_factor * unit_cost),
            )
        )
    return PlateCost(total=sum(ln.cost for ln in lines), lines=lines)


def plate_costs_for_items(location: Any) -> dict[UUID, int]:
    """item id → plate cost (cents) for every item with a recipe."""
    out: dict[UUID, int] = {}
    for recipe in Recipe.objects.filter(
        organization_id=location.organization_id, item__isnull=False
    ).prefetch_related("lines__ingredient"):
        out[recipe.item_id] = plate_cost(location, recipe).total  # type: ignore[index]
    return out


# --- Stock ---------------------------------------------------------------------------------------


def on_hand_from_ledger(location: Any, ingredient: Ingredient) -> Decimal:
    """INV-02 AC: on-hand reconstructed purely from the ledger."""
    total = StockMovement.objects.filter(location=location, ingredient=ingredient).aggregate(
        q=Sum("quantity")
    )["q"]
    return total or ZERO


@dataclass
class StockRow:
    ingredient: Ingredient
    stock: IngredientStock | None

    @property
    def on_hand(self) -> Decimal:
        return self.stock.on_hand if self.stock else ZERO

    @property
    def below_reorder(self) -> bool:
        return bool(
            self.stock
            and self.stock.reorder_point > 0
            and self.stock.on_hand <= self.stock.reorder_point
        )


def stock_rows(location: Any) -> list[StockRow]:
    stocks = {
        s.ingredient_id: s
        for s in IngredientStock.objects.filter(location=location).select_related("storage_zone")
    }
    return [
        StockRow(ingredient=i, stock=stocks.get(i.id)) for i in ingredients(location.organization)
    ]


def movements(
    location: Any, ingredient: Ingredient, *, limit: int = 100
) -> QuerySet[StockMovement]:
    return StockMovement.objects.filter(location=location, ingredient=ingredient).order_by(
        "-created_at"
    )[:limit]


def cost_history(
    location: Any, ingredient: Ingredient, *, limit: int = 20
) -> QuerySet[StockMovement]:
    return StockMovement.objects.filter(
        location=location, ingredient=ingredient, kind=MovementKind.RECEIVE
    ).order_by("-created_at")[:limit]


@dataclass
class VarianceLine:
    ingredient_id: UUID
    ingredient_name: str
    base_unit: str
    expected: Decimal
    counted: Decimal
    variance: Decimal
    variance_value: int


def count_variance(count: StockCount) -> list[VarianceLine]:
    """INV-05 variance vs theoretical, valued at the cost when counted."""
    return [
        VarianceLine(
            ingredient_id=line.ingredient_id,
            ingredient_name=line.ingredient.name,
            base_unit=line.ingredient.base_unit,
            expected=line.expected_quantity,
            counted=line.counted_quantity,
            variance=line.counted_quantity - line.expected_quantity,
            variance_value=round_half_up(
                (line.counted_quantity - line.expected_quantity) * line.unit_cost
            ),
        )
        for line in count.lines.select_related("ingredient").order_by("ingredient__name")
    ]


def waste_entries(location: Any, *, since: Any = None) -> QuerySet[WasteEntry]:
    qs = WasteEntry.objects.filter(location=location).select_related(
        "ingredient", "item", "created_by"
    )
    if since is not None:
        qs = qs.filter(created_at__gte=since)
    return qs.order_by("-created_at")


def purchase_order_detail(order: PurchaseOrder) -> dict[str, Any]:
    lines = [
        {
            "ingredient": line.ingredient.name,
            "unit": line.purchase_unit.name if line.purchase_unit else line.ingredient.base_unit,
            "quantity": line.quantity,
            "unit_price": int(line.unit_price),
            "total": round_half_up(line.quantity * Decimal(int(line.unit_price))),
        }
        for line in order.lines.select_related("ingredient", "purchase_unit").order_by("created_at")
    ]
    return {
        "number": order.number,
        "location": order.location.name,
        "supplier": order.supplier.name,
        "expected_on": order.expected_on,
        "notes": order.notes,
        "currency": order.location.currency,
        "lines": lines,
        "total": sum(ln["total"] for ln in lines),
    }


def modifier_adjustments(option: Any) -> list[dict[str, Any]]:
    return [
        {"ingredient_id": a.ingredient_id, "quantity": a.quantity}
        for a in ModifierAdjustment.objects.filter(option=option).order_by("created_at")
    ]


@dataclass(frozen=True)
class PrepRecipe:
    yield_quantity: Decimal  # base units of the prep item one batch makes
    lines: tuple[tuple[UUID, Decimal], ...]  # (ingredient id, gross base units per batch)


def item_recipe_usage(org: Any, item_ids: Iterable[UUID]) -> dict[UUID, dict[UUID, Decimal]]:
    """Menu item id → {ingredient id → base units used per portion} (ATLAS).

    Same arithmetic as sale depletion (recipe quantity ÷ yield factor), without modifiers.
    Prep ingredients appear as themselves, not exploded."""
    usage: dict[UUID, dict[UUID, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for item_id, ing_id, qty, yield_factor in RecipeLine.objects.filter(
        organization=org, recipe__item_id__in=list(item_ids)
    ).values_list("recipe__item_id", "ingredient_id", "quantity", "yield_factor"):
        usage[item_id][ing_id] += qty / yield_factor
    return {k: dict(v) for k, v in usage.items()}


def prep_recipes(org: Any) -> dict[UUID, PrepRecipe]:
    """Prep ingredient id → its batch recipe (ATLAS prep lists and purchasing)."""
    lines: dict[UUID, list[tuple[UUID, Decimal]]] = defaultdict(list)
    yields: dict[UUID, Decimal] = {}
    for prep_id, yield_qty, ing_id, qty, yield_factor in RecipeLine.objects.filter(
        organization=org, recipe__prep_ingredient__isnull=False
    ).values_list(
        "recipe__prep_ingredient_id",
        "recipe__yield_quantity",
        "ingredient_id",
        "quantity",
        "yield_factor",
    ):
        yields[prep_id] = yield_qty
        lines[prep_id].append((ing_id, qty / yield_factor))
    return {
        pid: PrepRecipe(yield_quantity=yields[pid], lines=tuple(ls)) for pid, ls in lines.items()
    }


def open_order_quantities(location: Any) -> dict[UUID, Decimal]:
    """Ingredient id → base units still to arrive on draft, sent or part-received POs."""
    out: dict[UUID, Decimal] = defaultdict(Decimal)
    for line in PurchaseOrderLine.objects.filter(
        order__location=location,
        order__organization_id=location.organization_id,
        order__status__in=["draft", "sent", "partially_received"],
    ).select_related("purchase_unit"):
        per = line.purchase_unit.base_quantity if line.purchase_unit else Decimal(1)
        remaining = line.quantity - line.received_quantity
        if remaining > 0:
            out[line.ingredient_id] += remaining * per
    return dict(out)


def movements_between(
    location: Any, kinds: Iterable[str], since: Any, until: Any
) -> QuerySet[StockMovement]:
    """Ledger rows of the given kinds created in [since, until) (shrinkage checks)."""
    return StockMovement.objects.filter(
        organization_id=location.organization_id,
        location=location,
        kind__in=list(kinds),
        created_at__gte=since,
        created_at__lt=until,
    ).select_related("ingredient")


@dataclass
class LedgerTotal:
    ingredient_id: UUID
    ingredient_name: str
    base_unit: str
    kind: str
    quantity: Decimal  # signed sum, base units
    value: Decimal  # signed sum of quantity x the unit cost stamped on each movement (minor units)


def ledger_totals(location: Any, kinds: Iterable[str], since: Any, until: Any) -> list[LedgerTotal]:
    """Per ingredient and movement kind: summed quantity and value over [since, until) (FIN-04).

    Each movement is valued at the unit cost recorded on it (the weighted-average cost at the
    time), so later cost changes never rewrite history.
    """
    rows = (
        StockMovement.objects.filter(
            organization_id=location.organization_id,
            location=location,
            kind__in=list(kinds),
            created_at__gte=since,
            created_at__lt=until,
        )
        .values("ingredient_id", "ingredient__name", "ingredient__base_unit", "kind")
        .annotate(
            qty=Sum("quantity"),
            value=Sum(
                ExpressionWrapper(
                    F("quantity") * F("unit_cost"),
                    output_field=DecimalField(max_digits=32, decimal_places=10),
                )
            ),
        )
        .order_by()
    )
    return [
        LedgerTotal(
            ingredient_id=r["ingredient_id"],
            ingredient_name=r["ingredient__name"],
            base_unit=r["ingredient__base_unit"],
            kind=r["kind"],
            quantity=r["qty"] or ZERO,
            value=r["value"] or ZERO,
        )
        for r in rows
    ]


# --- Transfers (INV-07) --------------------------------------------------------------------------


def _transfers(org_id: Any) -> QuerySet[Transfer]:
    return (
        Transfer.objects.filter(organization_id=org_id)
        .select_related("from_location", "to_location")
        .prefetch_related(
            Prefetch(
                "lines",
                queryset=TransferLine.objects.select_related("ingredient").order_by(
                    "ingredient__name"
                ),
            )
        )
    )


def outgoing_transfers(location: Any, *, status: str | None = None) -> QuerySet[Transfer]:
    qs = _transfers(location.organization_id).filter(from_location=location)
    if status:
        qs = qs.filter(status=status)
    return qs.order_by("-created_at")


def incoming_transfers(location: Any, *, status: str | None = None) -> QuerySet[Transfer]:
    """What other locations sent (drafts are the sender's business and stay hidden)."""
    qs = _transfers(location.organization_id).filter(to_location=location).exclude(status="draft")
    if status:
        qs = qs.filter(status=status)
    return qs.order_by("-created_at")


def get_transfer(location: Any, transfer_id: UUID | str, *, side: str | None = None) -> Transfer:
    """A transfer this location sends (``side="from"``), receives (``"to"``) or either."""
    if side == "from":
        qs = outgoing_transfers(location)
    elif side == "to":
        qs = incoming_transfers(location)
    else:
        qs = _transfers(location.organization_id).filter(
            Q(from_location=location) | (Q(to_location=location) & ~Q(status="draft"))
        )
    return get_or_404(qs, transfer_id)


def transfer_destinations(location: Any) -> list[Any]:
    return [
        loc
        for loc in tenancy_selectors.locations_for_scopes(
            org_ids=[location.organization_id], location_ids=[]
        )
        if loc.id != location.id
    ]
