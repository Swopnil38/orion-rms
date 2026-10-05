"""Channel partners: delivery aggregators (INT-07) and Reserve with Google (INT-09).

One ``PartnerConnection`` per location and provider holds the provider's store id and encrypted
credentials. Everything else hangs off it and is therefore scoped to one location.
"""

from __future__ import annotations

from django.db import models

from apps.core.models import BaseModel, LocationModel, TenantModel


class Provider(models.TextChoices):
    UBER_EATS = "ubereats", "Uber Eats"
    DOORDASH = "doordash", "DoorDash"
    GOOGLE_RESERVE = "google_reserve", "Reserve with Google"


DELIVERY_PROVIDERS = (Provider.UBER_EATS.value, Provider.DOORDASH.value)


class PartnerConnection(LocationModel):
    provider = models.CharField(max_length=16, choices=Provider.choices)
    # The provider's identifier for this restaurant. Globally unique per provider so an inbound
    # request can be routed to exactly one location; the secret below then authenticates it.
    store_id = models.CharField(max_length=80)
    enabled = models.BooleanField(default=False)
    # Fernet-encrypted JSON (core.crypto). Never returned by the API, never logged.
    credentials_enc = models.BinaryField(blank=True, default=b"")
    auto_accept = models.BooleanField(default=False)  # delivery only
    # Provider-specific options. Google: slot_minutes, service_start, service_end,
    # max_party_size, lead_minutes, horizon_days.
    options = models.JSONField(default=dict, blank=True)
    last_menu_sync_at = models.DateTimeField(null=True, blank=True)
    last_feed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider", "store_id"], name="partner_store_unique"),
            models.UniqueConstraint(
                fields=["location", "provider"], name="partner_location_provider_unique"
            ),
        ]


class ExternalMapping(TenantModel):
    """A provider item or modifier id and the ORION menu item/option it maps to.

    A row with neither ``item`` nor ``option`` set is *unmapped*: an inbound order that uses it
    waits for a manager instead of being injected or dropped.
    """

    connection = models.ForeignKey(
        PartnerConnection, on_delete=models.CASCADE, related_name="mappings"
    )
    kind = models.CharField(max_length=8)  # item | option
    external_id = models.CharField(max_length=120)
    external_name = models.CharField(max_length=200, blank=True)
    item = models.ForeignKey(
        "menu.Item", on_delete=models.CASCADE, null=True, blank=True, related_name="+"
    )
    option = models.ForeignKey(
        "menu.ModifierOption", on_delete=models.CASCADE, null=True, blank=True, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["connection", "kind", "external_id"], name="externalmapping_unique"
            )
        ]


class DeliveryStatus(models.TextChoices):
    NEEDS_MAPPING = "needs_mapping", "Needs menu mapping"
    PENDING_ACCEPT = "pending_accept", "Waiting for a manager"
    ACCEPTED = "accepted", "Accepted"
    READY = "ready", "Ready for pickup"
    PICKED_UP = "picked_up", "Picked up"
    COMPLETED = "completed", "Completed"
    REJECTED = "rejected", "Rejected"
    CANCELED = "canceled", "Canceled by provider"
    FAILED = "failed", "Could not be injected"


OPEN_DELIVERY = (
    DeliveryStatus.NEEDS_MAPPING,
    DeliveryStatus.PENDING_ACCEPT,
    DeliveryStatus.FAILED,
)


class DeliveryOrder(LocationModel):
    connection = models.ForeignKey(
        PartnerConnection, on_delete=models.CASCADE, related_name="orders"
    )
    external_id = models.CharField(max_length=120)
    display_id = models.CharField(max_length=40, blank=True)
    status = models.CharField(
        max_length=16, choices=DeliveryStatus.choices, default=DeliveryStatus.PENDING_ACCEPT
    )
    customer_name = models.CharField(max_length=120, blank=True)
    provider_total = models.PositiveIntegerField(default=0)  # minor units, as the provider states
    currency = models.CharField(max_length=3, default="USD")
    payload = models.JSONField(default=dict)  # the normalised order, kept verbatim
    check_ref = models.ForeignKey(
        "orders.Check",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        db_column="check_id",
    )
    problem = models.CharField(max_length=300, blank=True)  # why it needs a human
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["connection", "external_id"], name="deliveryorder_unique"
            )
        ]
        ordering = ["-created_at"]


class JobKind(models.TextChoices):
    STATUS = "status", "Order status"
    MENU = "menu", "Menu sync"
    AVAILABILITY = "availability", "Item availability (86)"
    FEED = "feed", "Reservation feed"


class JobStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    DONE = "done", "Done"
    DEAD = "dead", "Failed for good"


class OutboundJob(LocationModel):
    """The failure queue: every call to a partner is a job that is retried with backoff."""

    connection = models.ForeignKey(PartnerConnection, on_delete=models.CASCADE, related_name="jobs")
    kind = models.CharField(max_length=16, choices=JobKind.choices)
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=8, choices=JobStatus.choices, default=JobStatus.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(db_index=True)
    last_error = models.CharField(max_length=300, blank=True)
    done_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["status", "next_attempt_at"])]
        ordering = ["created_at"]


class GoogleBooking(LocationModel):
    """A booking made through Reserve with Google and the reservation it became."""

    connection = models.ForeignKey(
        PartnerConnection, on_delete=models.CASCADE, related_name="bookings"
    )
    booking_id = models.CharField(max_length=80)  # ours, returned to Google
    idempotency_token = models.CharField(max_length=128)
    reservation = models.ForeignKey("floor.Reservation", on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["connection", "booking_id"], name="googlebooking_id"),
            models.UniqueConstraint(
                fields=["connection", "idempotency_token"], name="googlebooking_token"
            ),
        ]


class SignedNonce(BaseModel):
    """Nonces of signed partner requests already accepted (replay protection)."""

    connection = models.ForeignKey(PartnerConnection, on_delete=models.CASCADE, related_name="+")
    nonce = models.CharField(max_length=128)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["connection", "nonce"], name="signednonce_unique")
        ]
