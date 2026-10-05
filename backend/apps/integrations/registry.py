"""Pick the adapter for each provider from ``INTEGRATIONS_MODE`` (``fake`` or ``live``).

Tests and local development always use fakes; live adapters need credentials from the
environment and are only constructed when ``INTEGRATIONS_MODE=live``.
"""

from __future__ import annotations

from functools import cache

from django.conf import settings

from .captcha import CaptchaVerifier, FakeCaptcha, TurnstileCaptcha
from .accounting import AccountingProvider, FakeAccounting
from .email import DjangoEmail, EmailSender
from .outbound_webhooks import FakeWebhookTransport, HttpxTransport, WebhookTransport
from .sms import FakeSms, SmsSender, TwilioSms
from .stripe_gateway import FakeGateway, PaymentGateway, StripeGateway
from .weather import FakeWeather, OpenMeteoWeather, WeatherProvider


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


@cache
def _fake_gateway() -> FakeGateway:
    return FakeGateway(secret=settings.ORION_FAKE_WEBHOOK_SECRET)


def payments() -> PaymentGateway:
    if live():
        return StripeGateway(settings.STRIPE_SECRET_KEY, settings.STRIPE_WEBHOOK_SECRET)
    return _fake_gateway()


def fake_gateway() -> FakeGateway:
    """The in-memory card gateway (tests and local only)."""
    return _fake_gateway()


@cache
def _fake_weather() -> FakeWeather:
    return FakeWeather()


def weather() -> WeatherProvider:
    if live():
        return OpenMeteoWeather()
    return _fake_weather()


def fake_weather() -> FakeWeather:
    """The deterministic weather source (tests and local only)."""
    return _fake_weather()


def captcha() -> CaptchaVerifier:
    if live():
        return TurnstileCaptcha(settings.CAPTCHA_SECRET_KEY)
    return FakeCaptcha()


@cache
def _fake_accounting(provider: str) -> FakeAccounting:
    return FakeAccounting(name=provider)


def accounting(provider: str) -> AccountingProvider:
    if live():
        from .accounting.live import build

        return build(provider)
    return _fake_accounting(provider)


def fake_accounting(provider: str = "qbo") -> FakeAccounting:
    """The in-memory QuickBooks/Xero (tests and local only)."""
    return _fake_accounting(provider)


@cache
def _fake_webhooks() -> FakeWebhookTransport:
    return FakeWebhookTransport()


def webhook_transport() -> WebhookTransport:
    if live():
        return HttpxTransport()
    return _fake_webhooks()


def fake_webhook_transport() -> FakeWebhookTransport:
    """Records outbound webhook deliveries (tests and local only)."""
    return _fake_webhooks()
