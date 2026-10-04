"""Raw inbound webhook events, stored once per provider event ID (Architecture §7.3)."""

from django.db import models

from apps.core.models import BaseModel


class WebhookEvent(BaseModel):
    provider = models.CharField(max_length=32)
    event_id = models.CharField(max_length=128)
    event_type = models.CharField(max_length=128)
    payload = models.JSONField()
    processed_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider", "event_id"], name="webhookevent_unique")
        ]
