"""Reserve with Google (INT-09): signed booking-server requests in, feed uploads out."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from .. import signing


class FeedUploadError(Exception):
    """The feed could not be delivered; the caller records the failure and retries."""


class GoogleReserveGateway(Protocol):
    def verify_request(
        self, *, secret: str, method: str, path: str, body: bytes, headers: Mapping[str, str]
    ) -> signing.VerifiedRequest:
        """Raise ``signing.SignatureError`` unless the request is correctly signed and fresh."""
        ...

    def upload_feed(self, *, merchant_id: str, secret: str, feed: dict[str, Any]) -> None:
        """Deliver the merchant/service/availability feed. Raises ``FeedUploadError``."""
        ...


@dataclass
class FakeGoogleReserve:
    feeds: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    fail_next: int = 0

    def reset(self) -> None:
        self.feeds.clear()
        self.fail_next = 0

    def verify_request(
        self, *, secret: str, method: str, path: str, body: bytes, headers: Mapping[str, str]
    ) -> signing.VerifiedRequest:
        return signing.verify(
            secret,
            header=headers.get(signing.HEADER, ""),
            method=method,
            path=path,
            body=body,
        )

    def upload_feed(self, *, merchant_id: str, secret: str, feed: dict[str, Any]) -> None:
        if self.fail_next > 0:
            self.fail_next -= 1
            raise FeedUploadError("feed endpoint unavailable")
        self.feeds.append((merchant_id, feed))


class LiveGoogleReserve(FakeGoogleReserve):
    """Request verification is the same HMAC scheme (partner gateway in front of Google's own
    OAuth/JWT auth). Feed upload to Google needs the owner's partner onboarding and credentials,
    so it is deliberately not implemented: it raises until that is approved."""

    def upload_feed(self, *, merchant_id: str, secret: str, feed: dict[str, Any]) -> None:
        raise FeedUploadError("Google Reserve feed upload is not configured")


__all__ = ["FakeGoogleReserve", "FeedUploadError", "GoogleReserveGateway", "LiveGoogleReserve"]
