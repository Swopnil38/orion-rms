from celery import shared_task

from . import google, selectors, services


@shared_task(acks_late=True)
def run_job(job_id: str) -> None:
    """Attempt one outbound partner call now (the beat task retries what is still due)."""
    services.run_job(job_id)


@shared_task(acks_late=True)
def process_outbound_jobs() -> int:
    """Every minute: retry due jobs. Each job is locked, so overlapping runs are safe."""
    return services.process_due_jobs()


@shared_task(acks_late=True)
def purge_signed_nonces() -> int:
    return services.purge_nonces()


@shared_task(acks_late=True)
def refresh_google_feeds() -> int:
    """Hourly: queue a reservation feed upload for every enabled Google connection."""
    return sum(google.request_feed(connection=c) for c in selectors.google_connections())
