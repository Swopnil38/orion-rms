from celery import shared_task

from . import services


@shared_task(acks_late=True, bind=True, max_retries=5)
def deliver_message(self, message_id: str) -> None:
    try:
        services.deliver(message_id)
    except Exception as exc:
        if self.request.retries >= self.max_retries:
            services.mark_failed(message_id)
            return
        raise self.retry(exc=exc, countdown=2 ** (self.request.retries + 2)) from exc
