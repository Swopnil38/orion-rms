"""Public guest surfaces: the online booking widget (FOH-05) and QR table ordering (FOH-06).

Everything a signed-out guest can reach is configured here per location. A guest is never
identified by a session: public requests carry a location slug or a signed token, and every
query is scoped from that (see ``tokens.py`` and ``services.py``).
"""

from datetime import time

from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.models import LocationModel
from apps.core.money import MoneyField


class PublicSettings(LocationModel):
    # Globally unique, URL-safe handle used in public links. Null until the owner picks one.
    public_slug = models.SlugField(max_length=80, unique=True, null=True, blank=True)

    # --- Online booking (FOH-05)
    booking_enabled = models.BooleanField(default=False)
    booking_max_days_ahead = models.PositiveSmallIntegerField(default=60)
    booking_min_notice_minutes = models.PositiveSmallIntegerField(default=60)
    booking_party_size_max = models.PositiveSmallIntegerField(default=8)
    booking_slot_minutes = models.PositiveSmallIntegerField(default=30)
    booking_first_slot = models.TimeField(default=time(17, 0))
    booking_last_slot = models.TimeField(default=time(21, 30))
    # Weekdays with no online booking, Monday = 0 (the location's local calendar).
    booking_closed_weekdays = ArrayField(
        models.PositiveSmallIntegerField(), default=list, blank=True
    )
    require_captcha = models.BooleanField(default=False)
    cancellation_policy = models.TextField(blank=True)
    # Free cancel or change until this long before the booking; later cancels forfeit a deposit.
    cancel_cutoff_hours = models.PositiveSmallIntegerField(default=24)
    # Deposit hold per cover (0 = no deposit). Applies to parties of at least
    # ``deposit_min_party_size`` and, when ``deposit_dates`` is not empty, only to those dates.
    deposit_per_cover = MoneyField(default=0)
    deposit_min_party_size = models.PositiveSmallIntegerField(default=1)
    deposit_dates = ArrayField(models.DateField(), default=list, blank=True)

    # --- QR table ordering and pay (FOH-06)
    qr_ordering_enabled = models.BooleanField(default=False)
    qr_payment_enabled = models.BooleanField(default=False)
    # False: guest orders wait for a server to confirm. True: they go straight to the kitchen.
    qr_auto_send = models.BooleanField(default=False)
    # Bumping this invalidates every printed table QR code at the location.
    qr_token_version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["location"], name="publicsettings_unique")]


class DepositStatus(models.TextChoices):
    PENDING = "pending", "Awaiting card"
    HELD = "held", "Held"
    CAPTURED = "captured", "Captured"
    RELEASED = "released", "Released"
    EXPIRED = "expired", "Expired"


class DepositHold(LocationModel):
    """A card authorization held for an online booking (FOH-05). One per reservation."""

    reservation = models.OneToOneField(
        "floor.Reservation", on_delete=models.PROTECT, related_name="+"
    )
    amount = MoneyField()
    status = models.CharField(
        max_length=10, choices=DepositStatus.choices, default=DepositStatus.PENDING
    )
    provider_intent_id = models.CharField(max_length=64, blank=True, db_index=True)
    card_brand = models.CharField(max_length=16, blank=True)
    card_last4 = models.CharField(max_length=4, blank=True)
    settled_at = models.DateTimeField(null=True, blank=True)


class GuestOrderStatus(models.TextChoices):
    PENDING = "pending", "Waiting for the server"
    SENT = "sent", "Sent to the kitchen"
    REJECTED = "rejected", "Declined"


class GuestOrder(LocationModel):
    """A cart a guest placed from the table QR (FOH-06). The lines live on the table's check
    (source ``guest``, unsent); this row tracks whether staff confirmed them."""

    table = models.ForeignKey("floor.Table", on_delete=models.PROTECT, related_name="+")
    client_id = models.UUIDField()  # idempotency key chosen by the guest's device
    check_id = models.UUIDField(db_index=True)
    status = models.CharField(
        max_length=10, choices=GuestOrderStatus.choices, default=GuestOrderStatus.PENDING
    )
    item_ids = models.JSONField(default=list)  # order item ids (strings) this cart added
    note = models.CharField(max_length=200, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["location", "client_id"], name="guestorder_unique_client_id"
            )
        ]
