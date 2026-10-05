from celery import shared_task

from . import services


@shared_task(acks_late=True)
def expire_unconfirmed_deposits() -> int:
    """Free tables whose online-booking deposit was never completed."""
    return services.expire_unconfirmed_deposits()
