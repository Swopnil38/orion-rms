"""Store inbound webhook events once per provider event ID (Architecture §7.3)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import WebhookEvent


def store_webhook_event(
    *, provider: str, event_id: str, event_type: str, payload: dict[str, Any]
) -> tuple[UUID, bool]:
    """Return (row id, created). A replayed provider event returns the existing row."""
    try:
        with transaction.atomic():
            row = WebhookEvent.objects.create(
                provider=provider, event_id=event_id, event_type=event_type, payload=payload
            )
            return row.id, True
    except IntegrityError:
        existing = WebhookEvent.objects.get(provider=provider, event_id=event_id)
        return existing.id, False


def webhook_payload(event_row_id: UUID | str) -> tuple[dict[str, Any], bool]:
    """(payload, already processed)."""
    row = WebhookEvent.objects.get(pk=event_row_id)
    return row.payload, row.processed_at is not None


def mark_webhook_processed(event_row_id: UUID | str, *, error: str = "") -> None:
    WebhookEvent.objects.filter(pk=event_row_id).update(
        processed_at=None if error else timezone.now(), error=error[:2000]
    )
