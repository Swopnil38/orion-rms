"""Checks and order items (POS-01..06, POS-09).

Every check and order item can carry a client-generated UUIDv7 so the offline POS can create
them locally and sync later without duplicates (Architecture §7.2).
"""

from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.models import LocationModel, TenantModel
from apps.core.money import MoneyField


class OrderSettings(LocationModel):
    """Per-location order policy (POS-05, POS-06)."""

    auto_gratuity_party_size = models.PositiveSmallIntegerField(default=0)  # 0 = off
    auto_gratuity_bp = models.PositiveIntegerField(default=1800)
    service_charge_taxable = models.BooleanField(default=False)
    # Staff who can take orders may apply discounts up to this percentage without approval.
    discount_limit_without_approval_bp = models.PositiveIntegerField(default=0)
    tip_presets_bp = ArrayField(models.PositiveIntegerField(), default=list, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["location"], name="ordersettings_unique")]


class ReasonKind(models.TextChoices):
    VOID = "void", "Void"
    COMP = "comp", "Comp"
    DISCOUNT = "discount", "Discount"
    REFUND = "refund", "Refund"
    PAY_OUT = "pay_out", "Pay-out"


class ReasonCode(TenantModel):
    kind = models.CharField(max_length=16, choices=ReasonKind.choices)
    label = models.CharField(max_length=80)
    is_active = models.BooleanField(default=True)


class DiscountKind(models.TextChoices):
    PERCENT = "percent", "Percent"
    AMOUNT = "amount", "Amount"


class Discount(TenantModel):
    """A configured discount (POS-05): percent (basis points) or fixed amount (cents)."""

    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=8, choices=DiscountKind.choices)
    value = models.PositiveIntegerField()  # bp for percent, cents for amount
    applies_to = models.CharField(max_length=8, default="check")  # check | item
    requires_approval = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)


class CheckMode(models.TextChoices):
    TABLE = "table", "Table service"
    COUNTER = "counter", "Counter"


class CheckStatus(models.TextChoices):
    OPEN = "open", "Open"
    CLOSED = "closed", "Closed"
    VOIDED = "voided", "Voided"


class Check(LocationModel):
    """A bill for a table or counter order (CLAUDE.md §13)."""

    number = models.PositiveIntegerField()
    business_day = models.DateField(db_index=True)
    mode = models.CharField(max_length=8, choices=CheckMode.choices, default=CheckMode.TABLE)
    status = models.CharField(max_length=8, choices=CheckStatus.choices, default=CheckStatus.OPEN)
    seating_id = models.UUIDField(null=True, blank=True, db_index=True)  # floor.Seating
    table_label = models.CharField(max_length=60, blank=True)
    server = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    guest = models.ForeignKey(
        "guests.Guest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    covers = models.PositiveSmallIntegerField(default=1)
    notes = models.TextField(blank=True)
    # Where the check came from: pos | delivery (INT-07). ``external_ref`` is the provider's
    # order id for delivery checks (empty for POS checks).
    source = models.CharField(max_length=16, default="pos")
    external_ref = models.CharField(max_length=80, blank=True)
    prices_include_tax = models.BooleanField(default=False)
    opened_at = models.DateTimeField()
    printed_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    # Totals, recomputed server-side by services.price_check() after every change.
    subtotal = MoneyField(default=0)  # items + modifiers, before discounts
    discount_total = MoneyField(default=0)
    service_charge_total = MoneyField(default=0)
    tax_total = MoneyField(default=0)
    total = MoneyField(default=0)  # amount due, excluding tips
    paid_total = MoneyField(default=0)  # payments applied to total (net of refunds)
    tip_total = MoneyField(default=0)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["location", "business_day", "number"], name="check_unique_number"
            )
        ]

    @property
    def balance_due(self) -> int:
        return int(self.total) - int(self.paid_total)


class ItemStatus(models.TextChoices):
    UNSENT = "unsent", "Not sent"
    HELD = "held", "Held"
    SENT = "sent", "Sent"
    REMOVED = "removed", "Removed"
    VOIDED = "voided", "Voided"


ACTIVE_ITEM_STATUSES = (ItemStatus.UNSENT, ItemStatus.HELD, ItemStatus.SENT)


class OrderItem(TenantModel):
    """One line on a check. Prices are snapshots taken by the server when the item is added."""

    check_ref = models.ForeignKey(
        Check, on_delete=models.CASCADE, related_name="items", db_column="check_id"
    )
    item = models.ForeignKey("menu.Item", on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=120)
    seat = models.PositiveSmallIntegerField(default=0)  # 0 = shared
    quantity = models.PositiveIntegerField(default=1)
    course = models.CharField(max_length=16)
    station = models.CharField(max_length=16)
    status = models.CharField(max_length=8, choices=ItemStatus.choices, default=ItemStatus.UNSENT)
    unit_price = MoneyField()
    modifiers = models.JSONField(
        default=list, blank=True
    )  # [{option_id, group_id, name, price_delta, parent}]
    modifiers_total = MoneyField(default=0)  # per unit
    notes = models.CharField(max_length=200, blank=True)
    allergy = models.CharField(max_length=200, blank=True)
    tax_rate_bp = models.PositiveIntegerField(default=0)
    # Computed by price_check():
    line_subtotal = MoneyField(default=0)
    line_discount = MoneyField(default=0)
    line_service_charge = MoneyField(default=0)
    line_tax = MoneyField(default=0)
    line_total = MoneyField(default=0)
    is_comp = models.BooleanField(default=False)
    fire_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    made_at = models.DateTimeField(null=True, blank=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    void_reason = models.CharField(max_length=80, blank=True)
    void_was_made = models.BooleanField(null=True, blank=True)
    added_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    sort_order = models.PositiveIntegerField(default=0)
    # Where the line came from: staff (POS), guest (QR table ordering, FOH-06).
    source = models.CharField(max_length=8, default="staff")


class AppliedDiscount(TenantModel):
    """A discount or comp on a check or one item (POS-05)."""

    check_ref = models.ForeignKey(
        Check, on_delete=models.CASCADE, related_name="discounts", db_column="check_id"
    )
    order_item = models.ForeignKey(
        OrderItem, on_delete=models.CASCADE, null=True, blank=True, related_name="discounts"
    )
    discount = models.ForeignKey(
        Discount, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=8, choices=DiscountKind.choices)
    value = models.PositiveIntegerField()
    is_comp = models.BooleanField(default=False)
    reason = models.CharField(max_length=80, blank=True)
    amount = MoneyField(default=0)  # computed
    approved_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    removed_at = models.DateTimeField(null=True, blank=True)
