from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any
from uuid import UUID

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.integrations import registry
from apps.integrations.email import Attachment

from .models import Channel, MessageStatus, Notification, OutboundMessage

logger = logging.getLogger(__name__)


@transaction.atomic
def notify(
    *,
    organization_id: UUID,
    user_id: int,
    kind: str,
    title: str,
    body: str = "",
    link: str = "",
    location_id: UUID | None = None,
) -> Notification:
    return Notification.objects.create(
        organization_id=organization_id,
        user_id=user_id,
        location_id=location_id,
        kind=kind,
        title=title,
        body=body,
        link=link,
    )


def notify_many(*, user_ids: list[int], **kwargs: Any) -> None:
    for user_id in dict.fromkeys(user_ids):
        notify(user_id=user_id, **kwargs)


@transaction.atomic
def mark_read(*, user: Any, notification_ids: list[UUID] | None = None) -> int:
    qs = Notification.objects.filter(user=user, read_at__isnull=True)
    if notification_ids is not None:
        qs = qs.filter(pk__in=notification_ids)
    return qs.update(read_at=timezone.now())


def _queue(
    *,
    organization_id: UUID,
    channel: str,
    to: str,
    body: str,
    kind: str,
    subject: str = "",
    location_id: UUID | None = None,
    dedupe_key: str | None = None,
    attachment: Attachment | None = None,
) -> OutboundMessage | None:
    """Store the message and deliver it after commit. Returns None for a duplicate dedupe_key."""
    if not to:
        return None
    try:
        with transaction.atomic():
            message = OutboundMessage.objects.create(
                organization_id=organization_id,
                location_id=location_id,
                channel=channel,
                to=to,
                subject=subject,
                body=body,
                kind=kind,
                dedupe_key=dedupe_key,
                attachment_name=attachment.filename if attachment else "",
                attachment=attachment.content if attachment else None,
                attachment_type=attachment.mimetype if attachment else "",
            )
    except IntegrityError:
        return None
    from .tasks import deliver_message

    transaction.on_commit(lambda: deliver_message.delay(str(message.id)))
    return message


def send_email(**kwargs: Any) -> OutboundMessage | None:
    return _queue(channel=Channel.EMAIL, **kwargs)


def send_sms(**kwargs: Any) -> OutboundMessage | None:
    return _queue(channel=Channel.SMS, **kwargs)


def _allowed(to: str) -> bool:
    allow = settings.ORION_OUTBOUND_ALLOWLIST
    return not allow or to in allow


def deliver(message_id: UUID | str) -> OutboundMessage:
    """Send one queued message. Idempotent: a message already sent is left alone.

    On provider failure the attempt and error are saved, then the exception is re-raised so the
    Celery task retries with backoff.
    """
    failure: Exception | None = None
    with transaction.atomic():
        message = OutboundMessage.objects.select_for_update().get(pk=message_id)
        if message.status != MessageStatus.QUEUED:
            return message
        message.attempts += 1
        if registry.live() and not _allowed(message.to):
            message.status = MessageStatus.SUPPRESSED
            message.save(update_fields=["status", "attempts", "updated_at"])
            return message
        try:
            provider_id = _send(message)
        except Exception as exc:  # provider failure: record it, retry later
            failure = exc
            message.error = type(exc).__name__
            message.save(update_fields=["attempts", "error", "updated_at"])
        else:
            message.status = MessageStatus.SENT
            message.provider_id = provider_id or ""
            message.sent_at = timezone.now()
            message.error = ""
            message.save()
    if failure is not None:
        logger.warning("message delivery failed", extra={"message_id": str(message.id)})
        raise failure
    return message


def _send(message: OutboundMessage) -> str:
    if message.channel == Channel.EMAIL:
        attachments = (
            [
                Attachment(
                    message.attachment_name, bytes(message.attachment), message.attachment_type
                )
            ]
            if message.attachment
            else None
        )
        return registry.email().send(
            to=message.to, subject=message.subject, body=message.body, attachments=attachments
        )
    return registry.sms().send(to=message.to, body=message.body)


@transaction.atomic
def mark_failed(message_id: UUID | str) -> None:
    OutboundMessage.objects.filter(pk=message_id, status=MessageStatus.QUEUED).update(
        status=MessageStatus.FAILED
    )


# --- Inbound SMS (FOH-04 "reply C to cancel") ---------------------------------------------------

InboundHandler = Callable[[str, str], bool]
_inbound_handlers: list[InboundHandler] = []


def register_inbound_sms_handler(handler: InboundHandler) -> None:
    """Higher apps register ``handler(from_number, body) -> handled``."""
    if handler not in _inbound_handlers:
        _inbound_handlers.append(handler)


def handle_inbound_sms(*, from_number: str, body: str) -> bool:
    return any(handler(from_number, body) for handler in list(_inbound_handlers))
