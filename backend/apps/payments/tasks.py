from celery import shared_task

from apps.integrations import services as integrations

from . import services


@shared_task(acks_late=True)
def expire_online_payments() -> int:
    """Free the balance held by guest QR payments that were never completed."""
    return services.expire_stale_online_payments()


@shared_task(acks_late=True, bind=True, max_retries=5)
def process_stripe_event(self, event_row_id: str) -> None:
    """Apply a stored Stripe event. Idempotent: payments ignore results they already have."""
    payload, done = integrations.webhook_payload(event_row_id)
    if done:
        return
    try:
        services.record_stripe_event(payload)
    except Exception as exc:
        integrations.mark_webhook_processed(event_row_id, error=repr(exc))
        raise self.retry(exc=exc, countdown=2 ** (self.request.retries + 2)) from exc
    integrations.mark_webhook_processed(event_row_id)
