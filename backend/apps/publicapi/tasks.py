from __future__ import annotations

from celery import shared_task

from . import services


@shared_task(acks_late=True)
def deliver_webhook(delivery_id: str) -> str:
    """One delivery attempt. Idempotent: a delivered delivery is never sent again."""
    return str(services.attempt_delivery(delivery_id).status)


@shared_task(acks_late=True)
def retry_due_deliveries() -> int:
    """Beat: send deliveries whose retry time has come (exponential backoff schedule)."""
    ids = services.due_delivery_ids()
    for delivery_id in ids:
        deliver_webhook.delay(str(delivery_id))
    return len(ids)
