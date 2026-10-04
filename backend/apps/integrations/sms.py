"""SMS adapters (INT-03). ``fake`` records messages in memory; ``live`` calls Twilio."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
from dataclasses import dataclass, field
from typing import Protocol

import httpx
from django.conf import settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SentSms:
    to: str
    body: str
    provider_id: str


class SmsSender(Protocol):
    def send(self, *, to: str, body: str) -> str:
        """Send and return the provider message ID. Raises on failure."""
        ...

    def verify_inbound(self, *, url: str, params: dict[str, str], signature: str) -> bool: ...


@dataclass
class FakeSms:
    outbox: list[SentSms] = field(default_factory=list)

    def send(self, *, to: str, body: str) -> str:
        provider_id = f"fake-sms-{len(self.outbox) + 1}"
        self.outbox.append(SentSms(to=to, body=body, provider_id=provider_id))
        logger.info("fake sms sent", extra={"provider_id": provider_id})
        return provider_id

    def verify_inbound(self, *, url: str, params: dict[str, str], signature: str) -> bool:
        return hmac.compare_digest(signature, settings.ORION_FAKE_WEBHOOK_SECRET)


class TwilioSms:
    def __init__(self, account_sid: str, auth_token: str, from_number: str) -> None:
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number

    def send(self, *, to: str, body: str) -> str:
        response = httpx.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{self.account_sid}/Messages.json",
            data={"To": to, "From": self.from_number, "Body": body},
            auth=(self.account_sid, self.auth_token),
            timeout=10,
        )
        response.raise_for_status()
        return str(response.json()["sid"])

    def verify_inbound(self, *, url: str, params: dict[str, str], signature: str) -> bool:
        payload = url + "".join(f"{k}{params[k]}" for k in sorted(params))
        digest = hmac.new(self.auth_token.encode(), payload.encode(), hashlib.sha1).digest()
        return hmac.compare_digest(base64.b64encode(digest).decode(), signature)
