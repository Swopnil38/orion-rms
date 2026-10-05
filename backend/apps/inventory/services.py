"""Inventory write side: ingredients, recipes, the stock ledger, purchasing, counts, prep, waste."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from apps.accounts import selectors as accounts_selectors
from apps.audit import services as audit
from apps.core import errors
from apps.core.events import publish
from apps.core.money import round_half_up
from apps.menu import selectors as menu_selectors
from apps.menu import services as menu_services
from apps.notifications import services as notifications
from apps.tenancy import selectors as tenancy_selectors

from . import pdf, selectors
from .events import StockBelowReorderPoint, StockCountApproved, TransferReceived
from .models import (
    CountStatus,
    Ingredient,
    IngredientStock,
    ModifierAdjustment,
    MovementKind,
    POStatus,
    PrepBatch,
    PrepTask,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseUnit,
    Receipt,
    ReceiptLine,
    Recipe,
    RecipeLine,
    StockCount,
    StockCountLine,
    StockMovement,
    StorageZone,
    Supplier,
    Transfer,
    TransferLine,
    TransferStatus,
    WasteEntry,
)

ZERO = Decimal(0)
AUTO_86_REASON = "out_of_stock"


def _actor_id(actor: Any) -> int | None:
    return getattr(actor, "pk", None)


def _user(actor: Any) -> Any:
    """The acting user, or None for a device-only KDS session (AnonymousUser has no pk)."""
    return actor if getattr(actor, "pk", None) else None


def _positive(value: Decimal, field_name: str) -> Decimal:
    value = Decimal(value)
    if value <= 0:
        raise errors.ValidationError(fields={field_name: ["Must be more than zero."]})
    return value


def _set(obj: Any, data: dict[str, Any], allowed: set[str]) -> None:
    for key, value in data.items():
        if key in allowed:
            setattr(obj, key, value)


# --- Zones, suppliers, ingredients (INV-01, INV-04) ----------------------------------------------


@transaction.atomic
def save_zone(
    *, location: Any, name: str, sort_order: int = 0, zone: StorageZone | None = None
) -> StorageZone:
    zone = zone or StorageZone(organization_id=location.organization_id, location=location)
    zone.name = name
    zone.sort_order = sort_order
    zone.save()
    return zone


SUPPLIER_FIELDS = {
    "name",
    "contact_name",
    "email",
    "phone",
    "lead_time_days",
    "minimum_order",
    "order_days",
    "notes",
}


@transaction.atomic
def save_supplier(
    *, organization: Any, data: dict[str, Any], supplier: Supplier | None = None, actor: Any = None
) -> Supplier:
    supplier = supplier or Supplier(organization=organization, created_by=actor)
    if any(not 0 <= d <= 6 for d in data.get("order_days", [])):
        raise errors.ValidationError(fields={"order_days": ["Days are 0 (Monday) to 6."]})
    _set(supplier, data, SUPPLIER_FIELDS)
    supplier.save()
    return supplier


INGREDIENT_FIELDS = {"name", "category", "base_unit", "allergens", "is_prep", "shelf_life_days"}


@transaction.atomic
def save_ingredient(
    *,
    organization: Any,
    data: dict[str, Any],
    ingredient: Ingredient | None = None,
    actor: Any = None,
) -> Ingredient:
    data = dict(data)
    if (
        ingredient is not None
        and data.get("base_unit", ingredient.base_unit) != ingredient.base_unit
        and StockMovement.objects.filter(ingredient=ingredient).exists()
    ):
        raise errors.BusinessRuleViolation(
            "The base unit cannot change once stock has moved.", code="base_unit_locked"
        )
    ingredient = ingredient or Ingredient(organization=organization, created_by=actor)
    if "preferred_supplier_id" in data:
        sid = data.pop("preferred_supplier_id")
        ingredient.preferred_supplier = selectors.get_supplier(organization, sid) if sid else None
    units = data.pop("purchase_units", None)
    _set(ingredient, data, INGREDIENT_FIELDS)
    ingredient.save()
    if units is not None:
        _save_purchase_units(ingredient, units)
    return ingredient


def _save_purchase_units(ingredient: Ingredient, units: list[dict[str, Any]]) -> None:
    existing = {u.id: u for u in ingredient.purchase_units.all()}
    keep = []
    for u in units:
        unit = existing.get(u["id"]) if u.get("id") else None
        if u.get("id") and unit is None:
            raise errors.ValidationError(fields={"purchase_units": ["Unknown purchase unit."]})
        unit = unit or PurchaseUnit(
            organization_id=ingredient.organization_id, ingredient=ingredient
        )
        unit.name = u["name"]
        unit.base_quantity = _positive(u["base_quantity"], "purchase_units")
        sid = u.get("supplier_id")
        unit.supplier = selectors.get_supplier(ingredient.organization, sid) if sid else None
        unit.save()
        keep.append(unit.id)
    # Units already used on orders stay; others are removed.
    for unit_id, unit in existing.items():
        if unit_id not in keep:
            try:
                with transaction.atomic():
                    unit.delete()
            except Exception:  # protected by an order line
                raise errors.BusinessRuleViolation(
                    f"{unit.name} is used on purchase orders and cannot be removed.",
                    code="unit_in_use",
                ) from None


@transaction.atomic
def set_stock_settings(
    *, ingredient: Ingredient, location: Any, data: dict[str, Any]
) -> IngredientStock:
    stock = _stock(ingredient, location)
    if "storage_zone_id" in data:
        zid = data.pop("storage_zone_id")
        stock.storage_zone = selectors.get_zone(location, zid) if zid else None
    for key in ("par_level", "reorder_point"):
        if key in data:
            if Decimal(data[key]) < 0:
                raise errors.ValidationError(fields={key: ["Cannot be negative."]})
            setattr(stock, key, Decimal(data[key]))
    stock.save()
    return stock


# --- Stock ledger (INV-02) -----------------------------------------------------------------------


def _stock(ingredient: Ingredient, location: Any) -> IngredientStock:
    stock, _ = IngredientStock.objects.select_for_update().get_or_create(
        ingredient=ingredient,
        location=location,
        defaults={"organization_id": ingredient.organization_id},
    )
    return stock


def post_movement(
    *,
    location: Any,
    ingredient: Ingredient,
    kind: str,
    quantity: Decimal,
    unit_cost: Decimal | None = None,
    source_type: str = "",
    source_id: str = "",
    reason: str = "",
    dedupe_key: str | None = None,
    expires_at: Any = None,
    actor: Any = None,
) -> StockMovement | None:
    """Append one ledger entry and update the cached on-hand. Must run inside a transaction.

    Returns None (and changes nothing) when ``dedupe_key`` was already posted, so retried or
    replayed requests never double-count.
    """
    if dedupe_key and StockMovement.objects.filter(dedupe_key=dedupe_key).exists():
        return None
    stock = _stock(ingredient, location)
    before = stock.on_hand
    try:
        with transaction.atomic():
            movement = StockMovement.objects.create(
                organization_id=location.organization_id,
                location=location,
                ingredient=ingredient,
                kind=kind,
                quantity=quantity,
                unit_cost=stock.avg_unit_cost if unit_cost is None else unit_cost,
                source_type=source_type,
                source_id=str(source_id),
                reason=reason,
                expires_at=expires_at,
                dedupe_key=dedupe_key,
                created_by=actor if getattr(actor, "pk", None) else None,
            )
    except IntegrityError:  # a concurrent request posted the same dedupe_key first
        return None
    stock.on_hand = before + quantity
    stock.save(update_fields=["on_hand", "updated_at"])
    _after_stock_change(location, ingredient, stock, before)
    return movement


def _after_stock_change(
    location: Any, ingredient: Ingredient, stock: IngredientStock, before: Decimal
) -> None:
    now = stock.on_hand
    if stock.reorder_point > 0 and before > stock.reorder_point >= now:
        publish(
            StockBelowReorderPoint(
                organization_id=location.organization_id,
                location_id=location.id,
                ingredient_id=ingredient.id,
                on_hand=now,
                reorder_point=stock.reorder_point,
            )
        )
        notifications.notify_many(
            user_ids=accounts_selectors.users_with_permission(location, "inventory.purchase"),
            organization_id=location.organization_id,
            location_id=location.id,
            kind="inventory.low_stock",
            title=f"{ingredient.name} is below its reorder point",
            body=(
                f"On hand {now.normalize()} {ingredient.base_unit}, "
                f"reorder at {stock.reorder_point.normalize()}."
            ),
            link=f"/m/{location.id}/inventory",
        )
    # MNU-05: auto-86 items that need this ingredient when it runs out, and bring them back
    # (only the ones ORION 86'd itself) when it is restocked.
    if before > 0 >= now or (before <= 0 < now):
        running_out = now <= 0
        for item in selectors.items_using(ingredient):
            settings = menu_selectors.item_settings_for_location(location, [item.id]).get(item.id)
            if running_out:
                menu_services.set_86(
                    item=item, location=location, is_86d=True, reason=AUTO_86_REASON
                )
            elif (
                settings
                and settings.is_86d
                and settings.eighty_six_reason == AUTO_86_REASON
                and not selectors.item_short_ingredients(location, item)
            ):
                menu_services.set_86(item=item, location=location, is_86d=False)


def _receive_cost(stock: IngredientStock, quantity: Decimal, unit_cost: Decimal) -> None:
    """Weighted-average cost after receiving ``quantity`` at ``unit_cost`` (INV-04)."""
    on_hand = max(stock.on_hand, ZERO)
    total = on_hand + quantity
    if total <= 0:
        return
    stock.avg_unit_cost = ((on_hand * stock.avg_unit_cost) + (quantity * unit_cost)) / total
    stock.last_unit_cost = unit_cost
    stock.save(update_fields=["avg_unit_cost", "last_unit_cost", "updated_at"])


# --- Recipes (MNU-04) ----------------------------------------------------------------------------


@transaction.atomic
def save_recipe(
    *,
    organization: Any,
    lines: list[dict[str, Any]],
    item_id: UUID | None = None,
    prep_ingredient_id: UUID | None = None,
    yield_quantity: Decimal = Decimal(1),
    actor: Any = None,
) -> Recipe:
    if (item_id is None) == (prep_ingredient_id is None):
        raise errors.ValidationError("A recipe is for one menu item or one prep ingredient.")
    if item_id is not None:
        item = menu_selectors.get_item(organization, item_id)
        recipe, _ = Recipe.objects.get_or_create(
            item=item, defaults={"organization": organization, "created_by": actor}
        )
    else:
        prep = selectors.get_ingredient(organization, prep_ingredient_id)  # type: ignore[arg-type]
        if not prep.is_prep:
            raise errors.ValidationError(
                fields={"prep_ingredient_id": ["Mark the ingredient as a prep item first."]}
            )
        recipe, _ = Recipe.objects.get_or_create(
            prep_ingredient=prep, defaults={"organization": organization, "created_by": actor}
        )
    recipe.yield_quantity = _positive(yield_quantity, "yield_quantity")
    recipe.save()
    ingredients = {
        i.id: i
        for i in selectors.ingredients(organization).filter(
            pk__in=[ln["ingredient_id"] for ln in lines]
        )
    }
    new_lines = []
    for order, line in enumerate(lines):
        ingredient = ingredients.get(UUID(str(line["ingredient_id"])))
        if ingredient is None:
            raise errors.NotFound("Ingredient not found.")
        yield_factor = Decimal(line.get("yield_factor", 1))
        if not ZERO < yield_factor <= 1:
            raise errors.ValidationError(
                fields={"lines": ["Yield must be above 0 and at most 1 (100%)."]}
            )
        new_lines.append(
            RecipeLine(
                organization=organization,
                recipe=recipe,
                ingredient=ingredient,
                quantity=_positive(line["quantity"], "lines"),
                yield_factor=yield_factor,
                sort_order=order,
            )
        )
    if recipe.prep_ingredient is not None:
        _reject_cycle(recipe.prep_ingredient, [line.ingredient for line in new_lines])
    RecipeLine.objects.filter(recipe=recipe).delete()
    RecipeLine.objects.bulk_create(new_lines)
    return recipe


def _reject_cycle(target: Ingredient, direct: list[Ingredient]) -> None:
    """MNU-04 AC: a sub-recipe may not (directly or indirectly) contain itself."""
    graph = selectors.prep_graph(target.organization)
    stack: list[tuple[UUID, list[str]]] = [(i.id, [i.name]) for i in direct]
    seen: set[UUID] = set()
    while stack:
        node, path = stack.pop()
        if node == target.id:
            chain = " → ".join([target.name, *path])
            raise errors.ValidationError(
                f"This would make a recipe cycle: {chain}.",
                code="recipe_cycle",
                fields={"lines": [chain]},
            )
        if node in seen:
            continue
        seen.add(node)
        for child_id, child_name in graph.get(node, []):
            stack.append((child_id, [*path, child_name]))


@transaction.atomic
def set_modifier_adjustments(
    *, organization: Any, option_id: UUID, adjustments: list[dict[str, Any]]
) -> None:
    option = menu_selectors.get_modifier_option(organization, option_id)
    ModifierAdjustment.objects.filter(option=option).delete()
    for adj in adjustments:
        ingredient = selectors.get_ingredient(organization, adj["ingredient_id"])
        quantity = Decimal(adj["quantity"])
        if quantity == 0:
            continue
        ModifierAdjustment.objects.create(
            organization=organization, option=option, ingredient=ingredient, quantity=quantity
        )


# --- Depletion (INV-03) --------------------------------------------------------------------------


@dataclass(frozen=True)
class SaleLine:
    """One sent order item: what to deplete for it."""

    source_id: UUID  # the OrderItem id
    item_id: UUID
    quantity: Decimal
    option_ids: list[UUID] = field(default_factory=list)


@transaction.atomic
def deplete_for_sale(*, location: Any, lines: list[SaleLine]) -> int:
    """Deplete recipe ingredients × quantity ÷ yield (+ modifier adjustments) for sent items.

    Idempotent per (order item, ingredient). Returns the number of movements posted.
    """
    usage = selectors.usage_for_sale(location.organization, lines)
    posted = 0
    # Lock stock rows in a stable order so concurrent sends cannot deadlock.
    for (source_id, ingredient_id), qty in sorted(
        usage.items(), key=lambda kv: (str(kv[0][1]), str(kv[0][0]))
    ):
        if qty == 0:
            continue
        ingredient = selectors.ingredient_by_id(ingredient_id)
        if post_movement(
            location=location,
            ingredient=ingredient,
            kind=MovementKind.SALE,
            quantity=-qty,
            source_type="order_item",
            source_id=str(source_id),
            dedupe_key=f"sale:{source_id}:{ingredient_id}",
        ):
            posted += 1
    return posted


@transaction.atomic
def reverse_sale(*, location: Any, source_id: UUID) -> int:
    """Put back what a sent item depleted (void marked "not made"). Idempotent."""
    posted = 0
    for movement in selectors.sale_movements(location, source_id):
        if post_movement(
            location=location,
            ingredient=movement.ingredient,
            kind=MovementKind.SALE_REVERSAL,
            quantity=-movement.quantity,
            unit_cost=movement.unit_cost,
            source_type="order_item",
            source_id=str(source_id),
            dedupe_key=f"reversal:{source_id}:{movement.ingredient_id}",
        ):
            posted += 1
    return posted


# --- Waste (KDS-06) ------------------------------------------------------------------------------


@transaction.atomic
def log_waste(
    *,
    location: Any,
    reason: str,
    quantity: Decimal,
    ingredient_id: UUID | None = None,
    item_id: UUID | None = None,
    note: str = "",
    actor: Any = None,
) -> WasteEntry:
    if (ingredient_id is None) == (item_id is None):
        raise errors.ValidationError("Log waste for one ingredient or one menu item.")
    quantity = _positive(quantity, "quantity")
    org = location.organization
    entry = WasteEntry(
        organization=org,
        location=location,
        reason=reason,
        quantity=quantity,
        note=note,
        created_by=_user(actor),
    )
    if ingredient_id is not None:
        entry.ingredient = selectors.get_ingredient(org, ingredient_id)
        usage = {entry.ingredient.id: quantity}
    else:
        entry.item = menu_selectors.get_item(org, item_id)  # type: ignore[arg-type]
        usage = {
            ing: qty
            for (_, ing), qty in selectors.usage_for_sale(
                org, [SaleLine(source_id=entry.id, item_id=entry.item.id, quantity=quantity)]
            ).items()
        }
    entry.save()
    cost = ZERO
    for ingredient_id_, qty in sorted(usage.items(), key=lambda kv: str(kv[0])):
        movement = post_movement(
            location=location,
            ingredient=selectors.ingredient_by_id(ingredient_id_),
            kind=MovementKind.WASTE,
            quantity=-qty,
            source_type="waste",
            source_id=str(entry.id),
            reason=reason,
            dedupe_key=f"waste:{entry.id}:{ingredient_id_}",
            actor=actor,
        )
        if movement:
            cost += qty * movement.unit_cost
    entry.cost = round_half_up(cost)
    entry.save(update_fields=["cost", "updated_at"])
    return entry


# --- Prep (KDS-06 prep list, INV-06 production) --------------------------------------------------


@transaction.atomic
def add_prep_task(
    *,
    location: Any,
    business_day: date,
    ingredient_id: UUID,
    quantity: Decimal,
    note: str = "",
    actor: Any = None,
) -> PrepTask:
    ingredient = selectors.get_ingredient(location.organization, ingredient_id)
    return PrepTask.objects.create(
        organization_id=location.organization_id,
        location=location,
        business_day=business_day,
        ingredient=ingredient,
        quantity=_positive(quantity, "quantity"),
        note=note,
        created_by=_user(actor),
    )


@transaction.atomic
def sync_generated_prep_tasks(
    *, location: Any, business_day: date, source: str, tasks: list[dict[str, Any]]
) -> list[PrepTask]:
    """Make the open generated prep tasks of ``source`` for the day match ``tasks``
    (KDS-06 R2: the ATLAS prep list). Idempotent: re-running with the same input changes
    nothing. Tasks already done and manual tasks are never touched; a generated task no longer
    needed is removed only while it is still open."""
    if source == "manual":
        raise errors.ValidationError(fields={"source": ["Generated tasks need a source."]})
    org = location.organization
    existing = {
        t.ingredient_id: t
        for t in PrepTask.objects.select_for_update().filter(
            location=location, business_day=business_day, source=source
        )
    }
    wanted: dict[UUID, dict[str, Any]] = {}
    for row in tasks:
        ingredient = selectors.get_ingredient(org, row["ingredient_id"])
        wanted[ingredient.id] = {
            "ingredient": ingredient,
            "quantity": _positive(Decimal(row["quantity"]), "quantity"),
            "note": str(row.get("note", ""))[:200],
        }
    for ing_id, old in existing.items():
        if ing_id not in wanted and old.done_at is None:
            old.delete()
    out = []
    for ing_id, row in wanted.items():
        found = existing.get(ing_id)
        if found is None:
            task = PrepTask.objects.create(
                organization=org,
                location=location,
                business_day=business_day,
                ingredient=row["ingredient"],
                quantity=row["quantity"],
                note=row["note"],
                source=source,
            )
        else:
            task = found
            if task.done_at is None and (task.quantity, task.note) != (
                row["quantity"],
                row["note"],
            ):
                task.quantity, task.note = row["quantity"], row["note"]
                task.save(update_fields=["quantity", "note", "updated_at"])
        out.append(task)
    return out


@transaction.atomic
def set_prep_task_done(*, task: PrepTask, done: bool, actor: Any = None) -> PrepTask:
    task = PrepTask.objects.select_for_update().get(pk=task.pk)
    task.done_at = timezone.now() if done else None
    task.done_by = _user(actor) if done else None
    task.save()
    return task


@transaction.atomic
def produce_batch(
    *,
    location: Any,
    ingredient_id: UUID,
    quantity: Decimal,
    task_id: UUID | None = None,
    actor: Any = None,
) -> PrepBatch:
    """INV-06: consume the prep recipe's ingredients; add the prep item to stock with an expiry."""
    org = location.organization
    prep = selectors.get_ingredient(org, ingredient_id)
    recipe = selectors.recipe_for_prep(prep)
    if recipe is None:
        raise errors.BusinessRuleViolation(f"{prep.name} has no recipe yet.", code="no_recipe")
    quantity = _positive(quantity, "quantity")
    task = selectors.get_prep_task(location, task_id) if task_id else None
    batch = PrepBatch(
        organization=org,
        location=location,
        ingredient=prep,
        quantity=quantity,
        task=task,
        created_by=_user(actor),
    )
    if prep.shelf_life_days:
        batch.expires_at = timezone.now() + timedelta(days=prep.shelf_life_days)
    batch.save()
    scale = quantity / recipe.yield_quantity
    total_cost = ZERO
    for line in sorted(recipe.lines.all(), key=lambda ln: str(ln.ingredient_id)):
        used = line.quantity / line.yield_factor * scale
        movement = post_movement(
            location=location,
            ingredient=line.ingredient,
            kind=MovementKind.PREP_USED,
            quantity=-used,
            source_type="prep_batch",
            source_id=str(batch.id),
            dedupe_key=f"prep_used:{batch.id}:{line.ingredient_id}",
            actor=actor,
        )
        if movement:
            total_cost += used * movement.unit_cost
    batch.unit_cost = total_cost / quantity
    batch.save(update_fields=["unit_cost", "updated_at"])
    stock = _stock(prep, location)
    _receive_cost(stock, quantity, batch.unit_cost)
    post_movement(
        location=location,
        ingredient=prep,
        kind=MovementKind.PREP_PRODUCED,
        quantity=quantity,
        unit_cost=batch.unit_cost,
        source_type="prep_batch",
        source_id=str(batch.id),
        expires_at=batch.expires_at,
        dedupe_key=f"prep_produced:{batch.id}",
        actor=actor,
    )
    if task is not None and task.done_at is None:
        set_prep_task_done(task=task, done=True, actor=actor)
    return batch


# --- Purchase orders and receiving (INV-04) ------------------------------------------------------


def _po_lines(
    org: Any, lines: list[dict[str, Any]]
) -> list[tuple[Ingredient, PurchaseUnit | None, Decimal, int]]:
    out = []
    for line in lines:
        ingredient = selectors.get_ingredient(org, line["ingredient_id"])
        unit = None
        if line.get("purchase_unit_id"):
            unit = selectors.get_purchase_unit(ingredient, line["purchase_unit_id"])
        price = line.get("unit_price", 0)
        if not isinstance(price, int) or isinstance(price, bool) or price < 0:
            raise errors.ValidationError(fields={"lines": ["Unit price must be whole cents."]})
        out.append((ingredient, unit, _positive(line["quantity"], "lines"), price))
    if not out:
        raise errors.ValidationError(fields={"lines": ["Add at least one line."]})
    return out


@transaction.atomic
def create_purchase_order(
    *,
    location: Any,
    supplier_id: UUID,
    lines: list[dict[str, Any]],
    expected_on: date | None = None,
    notes: str = "",
    source: str = "manual",
    actor: Any = None,
) -> PurchaseOrder:
    org = location.organization
    supplier = selectors.get_supplier(org, supplier_id)
    parsed = _po_lines(org, lines)
    # Serialise numbering per location by locking the location's existing orders.
    list(
        PurchaseOrder.objects.select_for_update()
        .filter(location=location)
        .values_list("id", flat=True)
    )
    number = (
        PurchaseOrder.objects.filter(location=location).aggregate(n=Max("number"))["n"] or 0
    ) + 1
    order = PurchaseOrder.objects.create(
        organization=org,
        location=location,
        supplier=supplier,
        number=number,
        expected_on=expected_on,
        notes=notes,
        source=source,
        created_by=actor,
    )
    _replace_lines(order, parsed)
    return order


def _replace_lines(
    order: PurchaseOrder, parsed: list[tuple[Ingredient, PurchaseUnit | None, Decimal, int]]
) -> None:
    PurchaseOrderLine.objects.filter(order=order).delete()
    PurchaseOrderLine.objects.bulk_create(
        PurchaseOrderLine(
            organization_id=order.organization_id,
            order=order,
            ingredient=ingredient,
            purchase_unit=unit,
            quantity=qty,
            unit_price=price,
        )
        for ingredient, unit, qty, price in parsed
    )


@transaction.atomic
def update_purchase_order(*, order: PurchaseOrder, data: dict[str, Any]) -> PurchaseOrder:
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    if order.status != POStatus.DRAFT:
        raise errors.InvalidTransition("Only draft orders can be edited.")
    if "lines" in data:
        _replace_lines(order, _po_lines(order.organization, data["lines"]))
    _set(order, data, {"expected_on", "notes"})
    order.save()
    return order


@transaction.atomic
def send_purchase_order(*, order: PurchaseOrder, actor: Any = None) -> PurchaseOrder:
    """Mark sent and email the supplier a PDF (when the supplier has an email address)."""
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    if order.status != POStatus.DRAFT:
        raise errors.InvalidTransition("Only draft orders can be sent.")
    order.status = POStatus.SENT
    order.sent_at = timezone.now()
    order.save()
    if order.supplier.email:
        from apps.integrations.email import Attachment

        document = pdf.purchase_order_pdf(selectors.purchase_order_detail(order))
        notifications.send_email(
            organization_id=order.organization_id,
            location_id=order.location_id,
            to=order.supplier.email,
            subject=f"Purchase order #{order.number} from {order.location.name}",
            body=(
                f"Hello {order.supplier.contact_name or order.supplier.name},\n\n"
                f"Please find purchase order #{order.number} attached.\n\n{order.location.name}"
            ),
            kind="inventory.purchase_order",
            dedupe_key=f"po:{order.id}",
            attachment=Attachment(f"PO-{order.number}.pdf", document, "application/pdf"),
        )
    return order


@transaction.atomic
def cancel_purchase_order(*, order: PurchaseOrder) -> PurchaseOrder:
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    if order.status not in (POStatus.DRAFT, POStatus.SENT):
        raise errors.InvalidTransition("Only draft or sent orders can be canceled.")
    order.status = POStatus.CANCELED
    order.save()
    return order


@transaction.atomic
def receive(
    *,
    location: Any,
    lines: list[dict[str, Any]],
    order_id: UUID | None = None,
    supplier_id: UUID | None = None,
    notes: str = "",
    actor: Any = None,
) -> Receipt:
    """J-07 / INV-04: receive against a PO (partial, substitutions, price changes) or ad hoc.

    Each line: ``ingredient_id``, ``quantity`` (purchase units, or base units without a unit),
    ``unit_price`` (cents per purchase unit), optional ``order_line_id`` and ``purchase_unit_id``.
    """
    org = location.organization
    order = None
    if order_id:
        order = selectors.get_purchase_order(location, order_id, lock=True)
        if order.status not in (POStatus.SENT, POStatus.PARTIAL, POStatus.DRAFT):
            raise errors.InvalidTransition("This order is already received or canceled.")
    supplier = (
        order.supplier
        if order
        else (selectors.get_supplier(org, supplier_id) if supplier_id else None)
    )
    receipt = Receipt.objects.create(
        organization=org,
        location=location,
        order=order,
        supplier=supplier,
        notes=notes,
        created_by=actor,
    )
    order_lines = {ln.id: ln for ln in order.lines.select_for_update()} if order else {}
    if not lines:
        raise errors.ValidationError(fields={"lines": ["Add at least one line."]})
    for line in lines:
        ingredient = selectors.get_ingredient(org, line["ingredient_id"])
        unit = (
            selectors.get_purchase_unit(ingredient, line["purchase_unit_id"])
            if line.get("purchase_unit_id")
            else None
        )
        quantity = _positive(line["quantity"], "lines")
        price = line["unit_price"]
        if not isinstance(price, int) or isinstance(price, bool) or price < 0:
            raise errors.ValidationError(fields={"lines": ["Unit price must be whole cents."]})
        order_line = None
        if line.get("order_line_id"):
            order_line = order_lines.get(UUID(str(line["order_line_id"])))
            if order_line is None:
                raise errors.NotFound("Order line not found.")
        base_qty = quantity * (unit.base_quantity if unit else Decimal(1))
        unit_cost = Decimal(price) / (unit.base_quantity if unit else Decimal(1))
        ReceiptLine.objects.create(
            organization=org,
            receipt=receipt,
            order_line=order_line,
            ingredient=ingredient,
            purchase_unit=unit,
            quantity=quantity,
            unit_price=price,
            base_quantity=base_qty,
            is_substitution=bool(order_line and order_line.ingredient_id != ingredient.id),
        )
        stock = _stock(ingredient, location)
        _receive_cost(stock, base_qty, unit_cost)
        post_movement(
            location=location,
            ingredient=ingredient,
            kind=MovementKind.RECEIVE,
            quantity=base_qty,
            unit_cost=unit_cost,
            source_type="receipt",
            source_id=str(receipt.id),
            dedupe_key=f"receive:{receipt.id}:{ingredient.id}:{line.get('order_line_id', '')}",
            actor=actor,
        )
        if order_line is not None:
            order_line.received_quantity += (
                quantity
                if not unit or unit.id == order_line.purchase_unit_id
                else (
                    base_qty
                    / (
                        order_line.purchase_unit.base_quantity
                        if order_line.purchase_unit
                        else Decimal(1)
                    )
                )
            )
            order_line.save(update_fields=["received_quantity", "updated_at"])
    if order is not None:
        complete = all(ln.received_quantity >= ln.quantity for ln in order.lines.all())
        order.status = POStatus.RECEIVED if complete else POStatus.PARTIAL
        order.save(update_fields=["status", "updated_at"])
    return receipt


# --- Stock counts (INV-05) -----------------------------------------------------------------------


@transaction.atomic
def start_count(
    *, location: Any, storage_zone_id: UUID | None = None, actor: Any = None
) -> StockCount:
    zone = selectors.get_zone(location, storage_zone_id) if storage_zone_id else None
    return StockCount.objects.create(
        organization_id=location.organization_id,
        location=location,
        storage_zone=zone,
        created_by=actor,
    )


@transaction.atomic
def record_counts(*, count: StockCount, lines: list[dict[str, Any]]) -> StockCount:
    """Enter or correct counted quantities. The expected (ledger) quantity is captured now, so
    sales during the count do not distort the variance."""
    count = StockCount.objects.select_for_update().get(pk=count.pk)
    if count.status != CountStatus.OPEN:
        raise errors.InvalidTransition("This count is no longer open.")
    for line in lines:
        ingredient = selectors.get_ingredient(count.organization, line["ingredient_id"])
        counted = Decimal(line["counted_quantity"])
        if counted < 0:
            raise errors.ValidationError(fields={"lines": ["Counts cannot be negative."]})
        stock = _stock(ingredient, count.location)
        StockCountLine.objects.update_or_create(
            count=count,
            ingredient=ingredient,
            defaults={
                "organization_id": count.organization_id,
                "counted_quantity": counted,
                "expected_quantity": stock.on_hand,
                "unit_cost": stock.avg_unit_cost,
            },
        )
    return count


@transaction.atomic
def submit_count(*, count: StockCount) -> StockCount:
    count = StockCount.objects.select_for_update().get(pk=count.pk)
    if count.status != CountStatus.OPEN:
        raise errors.InvalidTransition("This count is no longer open.")
    if not count.lines.exists():
        raise errors.BusinessRuleViolation(
            "Count at least one item before submitting.", code="empty_count"
        )
    count.status = CountStatus.SUBMITTED
    count.submitted_at = timezone.now()
    count.save()
    return count


@transaction.atomic
def approve_count(*, count: StockCount, actor: Any) -> StockCount:
    """Manager approval posts the variance as count adjustments to the ledger (audited)."""
    count = StockCount.objects.select_for_update().get(pk=count.pk)
    if count.status != CountStatus.SUBMITTED:
        raise errors.InvalidTransition("Only submitted counts can be approved.")
    variance_value = ZERO
    for line in count.lines.select_related("ingredient").order_by("ingredient_id"):
        delta = line.counted_quantity - line.expected_quantity
        if delta == 0:
            continue
        post_movement(
            location=count.location,
            ingredient=line.ingredient,
            kind=MovementKind.COUNT,
            quantity=delta,
            unit_cost=line.unit_cost,
            source_type="count",
            source_id=str(count.id),
            dedupe_key=f"count:{count.id}:{line.ingredient_id}",
            actor=actor,
        )
        variance_value += delta * line.unit_cost
    count.status = CountStatus.APPROVED
    count.approved_at = timezone.now()
    count.approved_by = actor
    count.save()
    audit.record(
        organization_id=count.organization_id,
        location_id=count.location_id,
        actor_id=_actor_id(actor),
        action="inventory.count_approved",
        object_type="stock_count",
        object_id=str(count.id),
        after={"lines": count.lines.count(), "variance_value": round_half_up(variance_value)},
    )
    publish(
        StockCountApproved(
            organization_id=count.organization_id, location_id=count.location_id, count_id=count.id
        )
    )
    return count


@transaction.atomic
def discard_count(*, count: StockCount) -> StockCount:
    count = StockCount.objects.select_for_update().get(pk=count.pk)
    if count.status in (CountStatus.APPROVED, CountStatus.DISCARDED):
        raise errors.InvalidTransition("This count is already closed.")
    count.status = CountStatus.DISCARDED
    count.save()
    return count


@transaction.atomic
def archive(*, obj: Any) -> Any:
    obj.archived_at = timezone.now()
    obj.save(update_fields=["archived_at", "updated_at"])
    return obj


# --- Transfers between locations (INV-07) --------------------------------------------------------


def _transfer_lines(org: Any, lines: list[dict[str, Any]]) -> list[tuple[Ingredient, Decimal]]:
    if not lines:
        raise errors.ValidationError(fields={"lines": ["Add at least one line."]})
    out: dict[UUID, tuple[Ingredient, Decimal]] = {}
    for line in lines:
        ingredient = selectors.get_ingredient(org, line["ingredient_id"])
        if ingredient.id in out:
            raise errors.ValidationError(fields={"lines": ["Each ingredient only once."]})
        out[ingredient.id] = (ingredient, _positive(line["quantity"], "lines"))
    return list(out.values())


def _replace_transfer_lines(transfer: Transfer, parsed: list[tuple[Ingredient, Decimal]]) -> None:
    TransferLine.objects.filter(transfer=transfer).delete()
    TransferLine.objects.bulk_create(
        TransferLine(
            organization_id=transfer.organization_id,
            transfer=transfer,
            ingredient=ingredient,
            quantity=qty,
        )
        for ingredient, qty in parsed
    )


@transaction.atomic
def create_transfer(
    *,
    from_location: Any,
    to_location_id: UUID,
    lines: list[dict[str, Any]],
    notes: str = "",
    actor: Any = None,
) -> Transfer:
    """A draft transfer from ``from_location`` to another location of the same organization."""
    to_location = tenancy_selectors.get_location(to_location_id)
    # Another organization's location is indistinguishable from one that does not exist.
    if to_location is None or to_location.organization_id != from_location.organization_id:
        raise errors.ValidationError(fields={"to_location_id": ["Choose one of your locations."]})
    if to_location.id == from_location.id:
        raise errors.ValidationError(
            fields={"to_location_id": ["Choose a different location to send to."]}
        )
    parsed = _transfer_lines(from_location.organization, lines)
    list(
        Transfer.objects.select_for_update()
        .filter(from_location=from_location)
        .values_list("id", flat=True)
    )
    number = (
        Transfer.objects.filter(from_location=from_location).aggregate(n=Max("number"))["n"] or 0
    ) + 1
    transfer = Transfer.objects.create(
        organization_id=from_location.organization_id,
        from_location=from_location,
        to_location=to_location,
        number=number,
        notes=notes,
        created_by=actor if getattr(actor, "pk", None) else None,
    )
    _replace_transfer_lines(transfer, parsed)
    return transfer


def _locked_transfer(transfer: Transfer) -> Transfer:
    return Transfer.objects.select_for_update().get(
        pk=transfer.pk, organization_id=transfer.organization_id
    )


@transaction.atomic
def update_transfer(*, transfer: Transfer, data: dict[str, Any]) -> Transfer:
    transfer = _locked_transfer(transfer)
    if transfer.status != TransferStatus.DRAFT:
        raise errors.InvalidTransition("Only draft transfers can be edited.")
    if "lines" in data:
        _replace_transfer_lines(transfer, _transfer_lines(transfer.organization, data["lines"]))
    if "notes" in data:
        transfer.notes = data["notes"]
    transfer.save()
    return transfer


def _transfer_value(lines: Any, field_name: str) -> int:
    return round_half_up(sum((getattr(ln, field_name) * ln.unit_cost for ln in lines), ZERO))


@transaction.atomic
def send_transfer(*, transfer: Transfer, actor: Any = None) -> Transfer:
    """Take the stock out of the sending location at its current average unit cost."""
    transfer = _locked_transfer(transfer)
    if transfer.status != TransferStatus.DRAFT:
        raise errors.InvalidTransition("Only draft transfers can be sent.")
    sender = transfer.from_location
    lines = list(transfer.lines.select_related("ingredient").order_by("ingredient_id"))
    if not lines:
        raise errors.BusinessRuleViolation("Add at least one line.", code="empty_transfer")
    for line in lines:
        stock = _stock(line.ingredient, sender)  # locked; ingredient order avoids deadlocks
        if stock.on_hand < line.quantity:
            raise errors.BusinessRuleViolation(
                f"Only {stock.on_hand.normalize()} {line.ingredient.base_unit} of "
                f"{line.ingredient.name} on hand; count it or send less.",
                code="insufficient_stock",
            )
        line.unit_cost = stock.avg_unit_cost
        line.save(update_fields=["unit_cost", "updated_at"])
        post_movement(
            location=sender,
            ingredient=line.ingredient,
            kind=MovementKind.TRANSFER_OUT,
            quantity=-line.quantity,
            unit_cost=line.unit_cost,
            source_type="transfer",
            source_id=str(transfer.id),
            dedupe_key=f"transfer:{transfer.id}:out:{line.ingredient_id}",
            actor=actor,
        )
    transfer.status = TransferStatus.SENT
    transfer.sent_at = timezone.now()
    transfer.sent_by = actor if getattr(actor, "pk", None) else None
    transfer.save()
    audit.record(
        organization_id=transfer.organization_id,
        location_id=sender.id,
        actor_id=_actor_id(actor),
        action="inventory.transfer_sent",
        object_type="transfer",
        object_id=str(transfer.id),
        after={
            "to_location_id": str(transfer.to_location_id),
            "lines": len(lines),
            "value": _transfer_value(lines, "quantity"),
        },
    )
    notifications.notify_many(
        user_ids=accounts_selectors.users_with_permission(
            transfer.to_location, "inventory.transfer"
        ),
        organization_id=transfer.organization_id,
        location_id=transfer.to_location_id,
        kind="inventory.transfer_incoming",
        title=f"Transfer #{transfer.number} is on its way from {sender.name}",
        body=f"{len(lines)} item(s). Check them in when they arrive.",
        link=f"/m/{transfer.to_location_id}/inventory",
    )
    return transfer


def _arrive_cost(stock: IngredientStock, quantity: Decimal, unit_cost: Decimal) -> None:
    """Weighted-average cost after stock arrives by transfer (last purchase price unchanged)."""
    on_hand = max(stock.on_hand, ZERO)
    total = on_hand + quantity
    if total <= 0:
        return
    stock.avg_unit_cost = ((on_hand * stock.avg_unit_cost) + (quantity * unit_cost)) / total
    stock.save(update_fields=["avg_unit_cost", "updated_at"])


@transaction.atomic
def receive_transfer(
    *, transfer: Transfer, lines: list[dict[str, Any]], notes: str = "", actor: Any = None
) -> Transfer:
    """Check in what arrived. Every line needs a received quantity (0 if nothing came); the
    difference from what was sent is kept as the line's variance and audited."""
    transfer = _locked_transfer(transfer)
    if transfer.status != TransferStatus.SENT:
        raise errors.InvalidTransition("Only sent transfers can be received.")
    receiver = transfer.to_location
    given: dict[str, Decimal] = {}
    for row in lines:
        qty = Decimal(row["received_quantity"])
        if qty < 0:
            raise errors.ValidationError(fields={"lines": ["Quantities cannot be negative."]})
        given[str(row["line_id"])] = qty
    transfer_lines = list(transfer.lines.select_related("ingredient").order_by("ingredient_id"))
    known = {str(ln.id) for ln in transfer_lines}
    if set(given) != known:
        raise errors.ValidationError(
            fields={"lines": ["Enter the received quantity for every line of this transfer."]}
        )
    for line in transfer_lines:
        received = given[str(line.id)]
        line.received_quantity = received
        line.variance = received - line.quantity
        line.save(update_fields=["received_quantity", "variance", "updated_at"])
        if received == 0:
            continue
        stock = _stock(line.ingredient, receiver)
        _arrive_cost(stock, received, line.unit_cost)
        post_movement(
            location=receiver,
            ingredient=line.ingredient,
            kind=MovementKind.TRANSFER_IN,
            quantity=received,
            unit_cost=line.unit_cost,
            source_type="transfer",
            source_id=str(transfer.id),
            dedupe_key=f"transfer:{transfer.id}:in:{line.ingredient_id}",
            actor=actor,
        )
    transfer.status = TransferStatus.RECEIVED
    transfer.received_at = timezone.now()
    transfer.received_by = actor if getattr(actor, "pk", None) else None
    transfer.receive_notes = notes
    transfer.save()
    variance_value = _transfer_value(transfer_lines, "variance")
    short = [ln for ln in transfer_lines if ln.variance != 0]
    audit.record(
        organization_id=transfer.organization_id,
        location_id=receiver.id,
        actor_id=_actor_id(actor),
        action="inventory.transfer_received",
        object_type="transfer",
        object_id=str(transfer.id),
        after={
            "from_location_id": str(transfer.from_location_id),
            "lines": len(transfer_lines),
            "variance_lines": len(short),
            "variance_value": variance_value,
        },
        reason=notes[:200],
    )
    publish(
        TransferReceived(
            organization_id=transfer.organization_id,
            from_location_id=transfer.from_location_id,
            to_location_id=transfer.to_location_id,
            transfer_id=transfer.id,
            variance_value=variance_value,
        )
    )
    if short:
        notifications.notify_many(
            user_ids=accounts_selectors.users_with_permission(
                transfer.from_location, "inventory.transfer"
            ),
            organization_id=transfer.organization_id,
            location_id=transfer.from_location_id,
            kind="inventory.transfer_variance",
            title=f"Transfer #{transfer.number} arrived with differences",
            body=f"{len(short)} line(s) differ from what was sent.",
            link=f"/m/{transfer.from_location_id}/inventory",
        )
    return transfer


@transaction.atomic
def cancel_transfer(*, transfer: Transfer, actor: Any = None) -> Transfer:
    """Cancel a draft, or a sent transfer that has not arrived: its stock goes back to the
    sender at the cost it left with."""
    transfer = _locked_transfer(transfer)
    if transfer.status not in (TransferStatus.DRAFT, TransferStatus.SENT):
        raise errors.InvalidTransition("Received or cancelled transfers cannot be cancelled.")
    was_sent = transfer.status == TransferStatus.SENT
    if was_sent:
        sender = transfer.from_location
        for line in transfer.lines.select_related("ingredient").order_by("ingredient_id"):
            stock = _stock(line.ingredient, sender)
            _arrive_cost(stock, line.quantity, line.unit_cost)
            post_movement(
                location=sender,
                ingredient=line.ingredient,
                kind=MovementKind.TRANSFER_IN,
                quantity=line.quantity,
                unit_cost=line.unit_cost,
                source_type="transfer",
                source_id=str(transfer.id),
                reason="cancelled",
                dedupe_key=f"transfer:{transfer.id}:return:{line.ingredient_id}",
                actor=actor,
            )
    transfer.status = TransferStatus.CANCELLED
    transfer.cancelled_at = timezone.now()
    transfer.save()
    audit.record(
        organization_id=transfer.organization_id,
        location_id=transfer.from_location_id,
        actor_id=_actor_id(actor),
        action="inventory.transfer_cancelled",
        object_type="transfer",
        object_id=str(transfer.id),
        after={"was_sent": was_sent},
    )
    return transfer
