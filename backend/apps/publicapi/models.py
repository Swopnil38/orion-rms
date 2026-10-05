"""Public API keys and outbound webhooks (INT-10).

API keys are shown once and stored only as a keyed hash. Webhook signing secrets must be
readable to sign each request, so they are stored encrypted (``core.crypto``). Deliveries are
unique per (endpoint, event id) so a replayed domain event never sends twice; every HTTP
attempt is an append-only ``WebhookAttempt`` row, which is the delivery log.
"""

from django.db import models

from apps.core.models import AppendOnlyModel, TenantModel


class ApiKey(TenantModel):
    name = models.CharField(max_length=80)
    prefix = models.CharField(max_length=12)  # shown in lists so a key can be recognised
    key_hash = models.CharField(max_length=64, unique=True)
    scopes = models.JSONField(default=list)
    rate_limit_per_minute = models.PositiveIntegerField(default=60)
    expires_at = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        indexes = [models.Index(fields=["organization", "revoked_at"])]


class WebhookEndpoint(TenantModel):
    url = models.URLField(max_length=500)
    description = models.CharField(max_length=120, blank=True)
    secret_encrypted = models.TextField()
    event_types = models.JSONField(default=list)
    is_active = models.BooleanField(default=True)
    disabled_reason = models.CharField(max_length=120, blank=True)
    consecutive_failures = models.PositiveIntegerField(default=0)
    deleted_at = models.DateTimeField(null=True, blank=True)


class DeliveryStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    DELIVERED = "delivered", "Delivered"
    FAILED = "failed", "Failed, will retry"
    DEAD = "dead", "Gave up"


class WebhookDelivery(TenantModel):
    endpoint = models.ForeignKey(WebhookEndpoint, on_delete=models.PROTECT, related_name="+")
    event_id = models.UUIDField()
    event_type = models.CharField(max_length=64)
    payload = models.JSONField()
    status = models.CharField(
        max_length=10, choices=DeliveryStatus.choices, default=DeliveryStatus.PENDING
    )
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_status_code = models.PositiveSmallIntegerField(null=True, blank=True)
    last_error = models.CharField(max_length=200, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["endpoint", "event_id"], name="webhookdelivery_unique")
        ]
        indexes = [models.Index(fields=["organization", "-created_at"])]


class WebhookAttempt(TenantModel, AppendOnlyModel):
    delivery = models.ForeignKey(WebhookDelivery, on_delete=models.PROTECT, related_name="+")
    number = models.PositiveIntegerField()
    status_code = models.PositiveSmallIntegerField(null=True, blank=True)
    error = models.CharField(max_length=200, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
