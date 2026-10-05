"""CAPTCHA adapter (INT-09 hook for public forms). ``fake`` accepts any token except ``fail``;
``live`` verifies a Cloudflare Turnstile token. Locations switch the requirement on per
``PublicSettings.require_captcha``; the hook is always wired so turning it on needs no deploy."""

from __future__ import annotations

import logging
from typing import Protocol

import httpx

logger = logging.getLogger(__name__)

VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
FAKE_FAIL_TOKEN = "fail"  # noqa: S105 (a test sentinel, not a credential)


class CaptchaVerifier(Protocol):
    def verify(self, *, token: str, remote_ip: str = "") -> bool: ...


class FakeCaptcha:
    def verify(self, *, token: str, remote_ip: str = "") -> bool:
        return bool(token) and token != FAKE_FAIL_TOKEN


class TurnstileCaptcha:
    def __init__(self, secret_key: str) -> None:
        self.secret_key = secret_key

    def verify(self, *, token: str, remote_ip: str = "") -> bool:
        if not token:
            return False
        try:
            response = httpx.post(
                VERIFY_URL,
                data={"secret": self.secret_key, "response": token, "remoteip": remote_ip},
                timeout=5,
            )
            return bool(response.json().get("success"))
        except Exception:  # fail closed: a CAPTCHA outage must not let bots through
            logger.warning("captcha verification unavailable")
            return False
