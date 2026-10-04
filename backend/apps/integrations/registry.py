"""Pick the adapter for each provider from ``INTEGRATIONS_MODE`` (``fake`` or ``live``).

Tests and local development always use fakes; live adapters need credentials from the
environment and are only constructed when ``INTEGRATIONS_MODE=live``.
"""

from __future__ import annotations

from functools import cache

from django.conf import settings

from .email import DjangoEmail, EmailSender
from .sms import FakeSms, SmsSender, TwilioSms


def live() -> bool:
    return bool(settings.INTEGRATIONS_MODE == "live")


@cache
def _fake_sms() -> FakeSms:
    return FakeSms()


def sms() -> SmsSender:
    if live():
        return TwilioSms(
            settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN, settings.TWILIO_FROM_NUMBER
        )
    return _fake_sms()


def fake_sms() -> FakeSms:
    """The in-memory SMS outbox (tests and local only)."""
    return _fake_sms()


def email() -> EmailSender:
    return DjangoEmail()
