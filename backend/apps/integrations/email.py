"""Email adapter (INT-02). Uses Django's mail backend: Mailpit locally, SMTP/API in production."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from django.conf import settings
from django.core.mail import EmailMessage


@dataclass(frozen=True)
class Attachment:
    filename: str
    content: bytes
    mimetype: str


class EmailSender(Protocol):
    def send(
        self, *, to: str, subject: str, body: str, attachments: list[Attachment] | None = None
    ) -> str: ...


class DjangoEmail:
    def send(
        self, *, to: str, subject: str, body: str, attachments: list[Attachment] | None = None
    ) -> str:
        message = EmailMessage(
            subject=subject, body=body, from_email=settings.DEFAULT_FROM_EMAIL, to=[to]
        )
        for a in attachments or []:
            message.attach(a.filename, a.content, a.mimetype)
        message.send(fail_silently=False)
        return message.extra_headers.get("Message-ID", "")
