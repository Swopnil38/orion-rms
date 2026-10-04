from celery import shared_task

from . import services


@shared_task(acks_late=True)
def send_reservation_reminders() -> int:
    return services.send_due_reminders()
