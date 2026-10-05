"""Live Uber Eats / DoorDash adapters.

NOT exercised against the real providers: they need live partner credentials, which the owner must
approve (CLAUDE.md section 2). They are thin and use the normalised payload shape from
``parse_generic_event``; live onboarding will need provider-specific payload translation here and
nowhere else. Signature: HMAC-SHA256 hex digest of the raw body keyed by the connection's webhook
secret, in the provider's signature header.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Mapping
from typing import Any

import httpx

from .base import Credentials, MenuPushItem, ProviderError, ProviderEvent, StatusUpdate
from .fake import parse_generic_event


class LiveAggregator:
    def __init__(self, provider: str, *, base_url: str, signature_header: str) -> None:
        self.provider = provider
        self.base_url = base_url
        self.signature_header = signature_header

    def verify_webhook(
        self,
        *,
        credentials: Credentials,
        method: str,
        path: str,
        body: bytes,
        headers: Mapping[str, str],
    ) -> bool:
        if not credentials.webhook_secret:
            return False
        expected = hmac.new(credentials.webhook_secret.encode(), body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, headers.get(self.signature_header, ""))

    def parse_event(self, payload: dict[str, Any]) -> ProviderEvent:
        return parse_generic_event(payload)

    def _post(self, path: str, credentials: Credentials, body: dict[str, Any]) -> None:
        try:
            response = httpx.post(
                f"{self.base_url}{path}",
                json=body,
                auth=(credentials.client_id, credentials.client_secret),
                timeout=10,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ProviderError(str(exc)) from exc

    def send_status(self, *, store_id: str, credentials: Credentials, update: StatusUpdate) -> None:
        self._post(
            f"/stores/{store_id}/orders/{update.external_order_id}/status",
            credentials,
            {"status": update.status, "reason": update.reason},
        )

    def push_menu(
        self, *, store_id: str, credentials: Credentials, items: list[MenuPushItem]
    ) -> None:
        self._post(
            f"/stores/{store_id}/menu",
            credentials,
            {
                "items": [
                    {
                        "id": i.external_id,
                        "name": i.name,
                        "description": i.description,
                        "price": i.price,
                        "category": i.category,
                        "available": i.available,
                    }
                    for i in items
                ]
            },
        )

    def set_item_availability(
        self, *, store_id: str, credentials: Credentials, external_item_id: str, available: bool
    ) -> None:
        self._post(
            f"/stores/{store_id}/items/{external_item_id}/availability",
            credentials,
            {"available": available},
        )
