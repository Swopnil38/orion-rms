"""Payments, refunds, cash drawers and house accounts (POS-04, POS-08).

Card data never touches ORION: payments store Stripe PaymentIntent IDs, brand and last 4 only.
``PaymentEntry``, ``DrawerMovement`` and ``HouseAccountEntry`` are append-only ledgers
(CLAUDE.md §3).
"""

from django.db import models

from apps.core.models import AppendOnlyModel, LocationModel, TenantModel
from apps.core.money import MoneyField


class Tender(models.TextChoices):
    CARD = "card", "Card"
    CASH = "cash", "Cash"
    EXTERNAL = "external", "Other"
    HOUSE = "house", "House account"


class PaymentStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    SUCCEEDED = "succeeded", "Succeeded"
    FAILED = "failed", "Failed"
    CANCELED = "canceled", "Canceled"
    PARTIALLY_REFUNDED = "partially_refunded", "Partially refunded"
    REFUNDED = "refunded", "Refunded"


PAID_STATUSES = (
    PaymentStatus.SUCCEEDED,
    PaymentStatus.PARTIALLY_REFUNDED,
    PaymentStatus.REFUNDED,
)


class DrawerStatus(models.TextChoices):
    OPEN = "open", "Open"
    CLOSED = "closed", "Closed"


class CashDrawer(LocationModel):
    name = models.CharField(max_length=40)
    is_active = models.BooleanField(default=True)


class DrawerSession(LocationModel):
    """One drawer from opening float to blind close (POS-08)."""

    drawer = models.ForeignKey(CashDrawer, on_delete=models.PROTECT, related_name="sessions")
    status = models.CharField(max_length=8, choices=DrawerStatus.choices, default=DrawerStatus.OPEN)
    business_day = models.DateField()
    opened_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    opened_at = models.DateTimeField()
    opening_float = MoneyField()
    closed_by = models.ForeignKey(
        "accounts.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    closed_at = models.DateTimeField(null=True, blank=True)
    counted_cash = MoneyField(null=True, blank=True)
    expected_cash = MoneyField(null=True, blank=True)
    over_short = MoneyField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["drawer"],
                condition=models.Q(status="open"),
                name="drawersession_one_open",
            )
        ]


class HouseAccount(TenantModel):
    """A customer (company, regular) allowed to charge checks and pay later (POS-04 [R2]).

    Org-wide: usable at every location. ``balance`` (what the customer owes) is a cache of the
    sum of its ``HouseAccountEntry`` ledger, changed only under ``select_for_update``.
    """

    name = models.CharField(max_length=120)
    contact_name = models.CharField(max_length=120, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=32, blank=True)
    credit_limit = MoneyField(default=0)
    balance = MoneyField(default=0)
    is_active = models.BooleanField(default=True)
    notes = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "name"], name="houseaccount_unique_name"
            )
        ]


class Payment(LocationModel):
    check_ref = models.ForeignKey(
        "orders.Check", on_delete=models.PROTECT, related_name="+", db_column="check_id"
    )
    tender = models.CharField(max_length=8, choices=Tender.choices)
    status = models.CharField(
        max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.PENDING
    )
    amount = MoneyField()  # applied to the check total
    tip = MoneyField(default=0)
    refunded_amount = MoneyField(default=0)
    refunded_tip = MoneyField(default=0)
    cash_tendered = MoneyField(null=True, blank=True)
    change_given = MoneyField(null=True, blank=True)
    provider_intent_id = models.CharField(max_length=64, null=True, blank=True, unique=True)
    reader_id = models.CharField(max_length=64, blank=True)
    card_brand = models.CharField(max_length=16, blank=True)
    card_last4 = models.CharField(max_length=4, blank=True)
    failure_code = models.CharField(max_length=64, blank=True)
    failure_message = models.CharField(max_length=200, blank=True)
    external_label = models.CharField(max_length=40, blank=True)
    seat = models.PositiveSmallIntegerField(null=True, blank=True)
    drawer_session = models.ForeignKey(
        DrawerSession, on_delete=models.PROTECT, null=True, blank=True, related_name="payments"
    )
    house_account = models.ForeignKey(
        HouseAccount, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    business_day = models.DateField(db_index=True)
    succeeded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["location", "business_day", "status"])]


class RefundStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    SUCCEEDED = "succeeded", "Succeeded"
    FAILED = "failed", "Failed"


class Refund(LocationModel):
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="refunds")
    amount = MoneyField()
    tip_amount = MoneyField(default=0)
    reason = models.CharField(max_length=80)
    status = models.CharField(
        max_length=10, choices=RefundStatus.choices, default=RefundStatus.PENDING
    )
    provider_refund_id = models.CharField(max_length=64, blank=True)
    approved_by = models.ForeignKey(
        "accounts.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    drawer_session = models.ForeignKey(
        DrawerSession, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )


class EntryKind(models.TextChoices):
    CHARGE = "charge", "Charge"
    REFUND = "refund", "Refund"


class PaymentEntry(LocationModel, AppendOnlyModel):
    """Payment history ledger: one row per money movement on a check (reporting source)."""

    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="+")
    refund = models.ForeignKey(
        Refund, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    check_ref = models.ForeignKey(
        "orders.Check", on_delete=models.PROTECT, related_name="+", db_column="check_id"
    )
    kind = models.CharField(max_length=8, choices=EntryKind.choices)
    tender = models.CharField(max_length=8, choices=Tender.choices)
    amount = MoneyField()  # signed: refunds are negative
    tip = MoneyField(default=0)  # signed
    business_day = models.DateField(db_index=True)
    staff = models.ForeignKey(
        "accounts.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    dedupe_key = models.CharField(max_length=120, unique=True)


class DrawerMovementKind(models.TextChoices):
    FLOAT = "float", "Opening float"
    SALE = "sale", "Cash sale"
    REFUND = "refund", "Cash refund"
    PAY_IN = "pay_in", "Pay-in"
    PAY_OUT = "pay_out", "Pay-out"


class DrawerMovement(LocationModel, AppendOnlyModel):
    session = models.ForeignKey(DrawerSession, on_delete=models.PROTECT, related_name="movements")
    kind = models.CharField(max_length=8, choices=DrawerMovementKind.choices)
    amount = MoneyField()  # signed: cash into the drawer is positive
    reason = models.CharField(max_length=80, blank=True)
    payment = models.ForeignKey(
        Payment, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    actor = models.ForeignKey(
        "accounts.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    dedupe_key = models.CharField(max_length=120, null=True, blank=True, unique=True)


class HouseEntryKind(models.TextChoices):
    CHARGE = "charge", "Charge"  # a check charged to the account (+)
    REFUND = "refund", "Refund"  # a refunded house payment (-)
    PAYMENT = "payment", "Payment received"  # the customer settles (-)


class SettlementMethod(models.TextChoices):
    CASH = "cash", "Cash"
    CHECK = "check", "Check"
    CARD = "card", "Card"
    BANK_TRANSFER = "bank_transfer", "Bank transfer"
    OTHER = "other", "Other"


class HouseAccountEntry(TenantModel, AppendOnlyModel):
    """House account ledger. Balance owed = sum(amount); charges are positive."""

    account = models.ForeignKey(HouseAccount, on_delete=models.PROTECT, related_name="entries")
    location = models.ForeignKey("tenancy.Location", on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=8, choices=HouseEntryKind.choices)
    amount = MoneyField()  # signed
    payment = models.ForeignKey(
        Payment, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    refund = models.ForeignKey(
        Refund, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    method = models.CharField(max_length=16, choices=SettlementMethod.choices, blank=True)
    reference = models.CharField(max_length=80, blank=True)
    business_day = models.DateField(db_index=True)
    dedupe_key = models.CharField(max_length=120, unique=True)

    class Meta:
        indexes = [models.Index(fields=["account", "business_day"])]
