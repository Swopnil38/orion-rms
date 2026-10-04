"""Ingredients, recipes, the stock ledger, purchasing, counts, prep and waste (MNU-04, INV-01..06,
KDS-06).

Quantities are ``Decimal`` in the ingredient's base unit (g, ml or each). Unit costs are
``Decimal`` minor units per base unit (a gram of saffron can cost a fraction of a cent); amounts
of money (PO lines, receipts) are integer minor units.
"""

from typing import Any

from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.models import AppendOnlyModel, LocationModel, TenantModel
from apps.core.money import MoneyField, round_half_up

QTY: dict[str, Any] = {"max_digits": 14, "decimal_places": 4}
COST: dict[str, Any] = {"max_digits": 18, "decimal_places": 6}


class BaseUnit(models.TextChoices):
    GRAM = "g", "Gram"
    MILLILITRE = "ml", "Millilitre"
    EACH = "each", "Each"


class IngredientCategory(models.TextChoices):
    PRODUCE = "produce", "Produce"
    PROTEIN = "protein", "Meat & fish"
    DAIRY = "dairy", "Dairy"
    DRY = "dry", "Dry goods"
    BEVERAGE = "beverage", "Beverage"
    PACKAGING = "packaging", "Packaging"
    PREP = "prep", "Prep item"
    OTHER = "other", "Other"


class StorageZone(LocationModel):
    name = models.CharField(max_length=80)
    sort_order = models.PositiveIntegerField(default=0)
    archived_at = models.DateTimeField(null=True, blank=True)


class Supplier(TenantModel):
    name = models.CharField(max_length=120)
    contact_name = models.CharField(max_length=120, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=32, blank=True)
    lead_time_days = models.PositiveSmallIntegerField(default=1)
    minimum_order = MoneyField(default=0)
    order_days = ArrayField(models.PositiveSmallIntegerField(), default=list, blank=True)  # 0 = Mon
    notes = models.TextField(blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)


class Ingredient(TenantModel):
    name = models.CharField(max_length=120)
    category = models.CharField(max_length=16, choices=IngredientCategory.choices, default="other")
    base_unit = models.CharField(max_length=8, choices=BaseUnit.choices)
    allergens = ArrayField(models.CharField(max_length=16), default=list, blank=True)
    is_prep = models.BooleanField(default=False)  # made in-house from its own recipe (INV-06)
    shelf_life_days = models.PositiveSmallIntegerField(null=True, blank=True)
    preferred_supplier = models.ForeignKey(
        Supplier, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    archived_at = models.DateTimeField(null=True, blank=True)


class PurchaseUnit(TenantModel):
    """How an ingredient is bought, e.g. "case of 6 × 1 kg" = 6000 g."""

    ingredient = models.ForeignKey(
        Ingredient, on_delete=models.CASCADE, related_name="purchase_units"
    )
    name = models.CharField(max_length=80)
    base_quantity = models.DecimalField(**QTY)
    supplier = models.ForeignKey(
        Supplier, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )


class IngredientStock(LocationModel):
    """Per-location stock settings and cached values. ``on_hand`` mirrors the ledger sum and is
    updated in the same transaction as every movement (INV-02)."""

    ingredient = models.ForeignKey(Ingredient, on_delete=models.CASCADE, related_name="stock")
    storage_zone = models.ForeignKey(
        StorageZone, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    par_level = models.DecimalField(**QTY, default=0)
    reorder_point = models.DecimalField(**QTY, default=0)
    on_hand = models.DecimalField(**QTY, default=0)
    avg_unit_cost = models.DecimalField(**COST, default=0)
    last_unit_cost = models.DecimalField(**COST, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["ingredient", "location"], name="ingredientstock_unique"
            )
        ]


class MovementKind(models.TextChoices):
    RECEIVE = "receive", "Received"
    SALE = "sale", "Sale depletion"
    SALE_REVERSAL = "sale_reversal", "Void reversal"
    WASTE = "waste", "Waste"
    TRANSFER_IN = "transfer_in", "Transfer in"
    TRANSFER_OUT = "transfer_out", "Transfer out"
    COUNT = "count", "Count adjustment"
    PREP_PRODUCED = "prep_produced", "Prep produced"
    PREP_USED = "prep_used", "Used in prep"


class StockMovement(LocationModel, AppendOnlyModel):
    """Append-only stock ledger. On-hand = sum(quantity) per ingredient and location (INV-02)."""

    ingredient = models.ForeignKey(Ingredient, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=16, choices=MovementKind.choices)
    quantity = models.DecimalField(**QTY)  # signed, base units
    unit_cost = models.DecimalField(**COST, default=0)
    source_type = models.CharField(max_length=32, blank=True)
    source_id = models.CharField(max_length=64, blank=True)
    reason = models.CharField(max_length=32, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    # Unique per logical effect, so replays (retries, duplicate events) never double-count.
    dedupe_key = models.CharField(max_length=200, null=True, blank=True, unique=True)

    class Meta:
        indexes = [models.Index(fields=["location", "ingredient", "created_at"])]


class Recipe(TenantModel):
    """What one portion of a menu item, or one batch of a prep ingredient, is made of (MNU-04)."""

    item = models.OneToOneField(
        "menu.Item", on_delete=models.CASCADE, null=True, blank=True, related_name="+"
    )
    prep_ingredient = models.OneToOneField(
        Ingredient, on_delete=models.CASCADE, null=True, blank=True, related_name="recipe"
    )
    yield_quantity = models.DecimalField(**QTY, default=1)  # prep: base units per batch

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(item__isnull=False, prep_ingredient__isnull=True)
                | models.Q(item__isnull=True, prep_ingredient__isnull=False),
                name="recipe_item_xor_prep",
            )
        ]


class RecipeLine(TenantModel):
    recipe = models.ForeignKey(Recipe, on_delete=models.CASCADE, related_name="lines")
    ingredient = models.ForeignKey(Ingredient, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(**QTY)  # usable quantity, base units
    yield_factor = models.DecimalField(max_digits=5, decimal_places=4, default=1)  # 0 < y <= 1
    sort_order = models.PositiveIntegerField(default=0)


class ModifierAdjustment(TenantModel):
    """Choosing a modifier option changes what is depleted, e.g. "add bacon" (MNU-03)."""

    option = models.ForeignKey("menu.ModifierOption", on_delete=models.CASCADE, related_name="+")
    ingredient = models.ForeignKey(Ingredient, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(**QTY)  # signed: negative removes ("no onions")


class POStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SENT = "sent", "Sent"
    PARTIAL = "partially_received", "Partially received"
    RECEIVED = "received", "Received"
    CANCELED = "canceled", "Canceled"


class PurchaseOrder(LocationModel):
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="+")
    number = models.PositiveIntegerField()
    status = models.CharField(max_length=20, choices=POStatus.choices, default=POStatus.DRAFT)
    expected_on = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    source = models.CharField(max_length=16, default="manual")  # manual | suggested (R2)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["location", "number"], name="po_unique_number")
        ]


class PurchaseOrderLine(TenantModel):
    order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="lines")
    ingredient = models.ForeignKey(Ingredient, on_delete=models.PROTECT, related_name="+")
    purchase_unit = models.ForeignKey(
        PurchaseUnit, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    quantity = models.DecimalField(**QTY)  # in purchase units (or base units when none)
    unit_price = MoneyField()  # per purchase unit
    received_quantity = models.DecimalField(**QTY, default=0)


class Receipt(LocationModel):
    order = models.ForeignKey(
        PurchaseOrder, on_delete=models.PROTECT, null=True, blank=True, related_name="receipts"
    )
    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    notes = models.TextField(blank=True)


class ReceiptLine(TenantModel):
    receipt = models.ForeignKey(Receipt, on_delete=models.CASCADE, related_name="lines")
    order_line = models.ForeignKey(
        PurchaseOrderLine, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    ingredient = models.ForeignKey(Ingredient, on_delete=models.PROTECT, related_name="+")
    purchase_unit = models.ForeignKey(
        PurchaseUnit, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    quantity = models.DecimalField(**QTY)
    unit_price = MoneyField()
    base_quantity = models.DecimalField(**QTY)
    is_substitution = models.BooleanField(default=False)


class CountStatus(models.TextChoices):
    OPEN = "open", "Open"
    SUBMITTED = "submitted", "Submitted"
    APPROVED = "approved", "Approved"
    DISCARDED = "discarded", "Discarded"


class StockCount(LocationModel):
    storage_zone = models.ForeignKey(
        StorageZone, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    status = models.CharField(max_length=16, choices=CountStatus.choices, default=CountStatus.OPEN)
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )


class StockCountLine(TenantModel):
    count = models.ForeignKey(StockCount, on_delete=models.CASCADE, related_name="lines")
    ingredient = models.ForeignKey(Ingredient, on_delete=models.PROTECT, related_name="+")
    counted_quantity = models.DecimalField(**QTY)
    expected_quantity = models.DecimalField(**QTY)  # ledger on-hand when counted
    unit_cost = models.DecimalField(**COST, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["count", "ingredient"], name="countline_unique")
        ]


class WasteReason(models.TextChoices):
    OVERPRODUCTION = "overproduction", "Overproduction"
    SPOILED = "spoiled", "Spoiled"
    DROPPED = "dropped", "Dropped"
    RETURNED = "returned", "Returned"


class WasteEntry(LocationModel):
    """KDS-06 waste log: an ingredient, or a menu item (depleted through its recipe)."""

    ingredient = models.ForeignKey(
        Ingredient, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    item = models.ForeignKey(
        "menu.Item", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    quantity = models.DecimalField(**QTY)
    reason = models.CharField(max_length=16, choices=WasteReason.choices)
    cost = MoneyField(default=0)
    note = models.CharField(max_length=200, blank=True)


class PrepTask(LocationModel):
    """A line on the day's prep list (KDS-06); done when a batch is produced or checked off."""

    business_day = models.DateField()
    ingredient = models.ForeignKey(Ingredient, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(**QTY)
    note = models.CharField(max_length=200, blank=True)
    source = models.CharField(max_length=16, default="manual")  # manual | atlas (R2)
    done_at = models.DateTimeField(null=True, blank=True)
    done_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )


class PrepBatch(LocationModel):
    """INV-06: producing a batch of a prep ingredient."""

    ingredient = models.ForeignKey(Ingredient, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(**QTY)
    unit_cost = models.DecimalField(**COST, default=0)
    expires_at = models.DateTimeField(null=True, blank=True)
    task = models.ForeignKey(
        PrepTask, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )


class TransferStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SENT = "sent", "Sent"
    RECEIVED = "received", "Received"
    CANCELLED = "cancelled", "Cancelled"


class Transfer(TenantModel):
    """INV-07: stock moved between two locations of one organization (e.g. from a commissary).

    Sending posts ``transfer_out`` at the sender at its average unit cost; receiving posts
    ``transfer_in`` at the destination for what actually arrived. Any difference stays on the
    lines as a variance.
    """

    from_location = models.ForeignKey(
        "tenancy.Location", on_delete=models.PROTECT, related_name="+"
    )
    to_location = models.ForeignKey("tenancy.Location", on_delete=models.PROTECT, related_name="+")
    number = models.PositiveIntegerField()
    status = models.CharField(
        max_length=16, choices=TransferStatus.choices, default=TransferStatus.DRAFT
    )
    notes = models.TextField(blank=True)
    receive_notes = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    sent_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    received_at = models.DateTimeField(null=True, blank=True)
    received_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["from_location", "number"], name="transfer_unique_number"
            ),
            models.CheckConstraint(
                condition=~models.Q(from_location=models.F("to_location")),
                name="transfer_distinct_locations",
            ),
        ]
        indexes = [
            models.Index(fields=["from_location", "status"]),
            models.Index(fields=["to_location", "status"]),
        ]


class TransferLine(TenantModel):
    transfer = models.ForeignKey(Transfer, on_delete=models.CASCADE, related_name="lines")
    ingredient = models.ForeignKey(Ingredient, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(**QTY)  # sent, base units
    unit_cost = models.DecimalField(**COST, default=0)  # sender's average cost when sent
    received_quantity = models.DecimalField(**QTY, null=True, blank=True)
    variance = models.DecimalField(**QTY, default=0)  # received - sent (negative = short)

    @property
    def value(self) -> int:
        """What was sent, in minor units at the carried cost."""
        return round_half_up(self.quantity * self.unit_cost)

    @property
    def variance_value(self) -> int:
        return round_half_up(self.variance * self.unit_cost)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["transfer", "ingredient"], name="transferline_unique_ingredient"
            )
        ]
