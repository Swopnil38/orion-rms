"""Celery tasks. Each is idempotent and keyed by the record it works on."""

from __future__ import annotations

from celery import shared_task

from . import campaign_services, feedback_services, services


@shared_task(acks_late=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=5)
def sync_check_points(organization_id: str, check_id: str) -> int:
    """Make the points on a check match its state (earn on close, give back on reopen/void)."""
    from uuid import UUID

    return services.sync_check_earn(organization_id=UUID(organization_id), check_id=UUID(check_id))


@shared_task(acks_late=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=5)
def release_check_redemptions(organization_id: str, check_id: str) -> int:
    from uuid import UUID

    return services.release_redemptions_for_check(
        organization_id=UUID(organization_id), check_id=UUID(check_id)
    )


@shared_task(acks_late=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=5)
def queue_feedback_request(organization_id: str, check_id: str) -> bool:
    from uuid import UUID

    row = feedback_services.request_for_check(
        organization_id=UUID(organization_id), check_id=UUID(check_id)
    )
    return row is not None


@shared_task(acks_late=True)
def send_due_feedback_requests() -> int:
    return feedback_services.send_due()


@shared_task(acks_late=True)
def process_due_campaigns() -> int:
    return campaign_services.process_due()


@shared_task(acks_late=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def process_campaign_task(campaign_id: str) -> bool:
    return campaign_services.process_campaign(campaign_id=campaign_id)
