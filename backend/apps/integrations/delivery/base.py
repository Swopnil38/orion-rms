"""Delivery aggregator adapter contract (INT-07: Uber Eats, DoorDash)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol


class ProviderError(Exception):
    """A call to the provider failed; the caller queues a retry."""


@dataclass(frozen=True)
class ProviderModifier:
    external_id: str
    name: str
    quantity: int = 1


@dataclass(frozen=True)
class ProviderLine:
    external_id: str
    name: str
    quantity: int
    modifiers: tuple[ProviderModifier, ...] = ()
    notes: str = ""


@dataclass(frozen=True)
class ProviderOrder:
    external_id: str
    display_id: str
    customer_name: str
    total: int  # what the provider says the order is worth, minor units (reconciliation only)
    currency: str
    lines: tuple[ProviderLine, ...]
    notes: str = ""
    scheduled_for: str = ""


@dataclass(frozen=True)
class ProviderEvent:
    event_id: str
    kind: str  # order.created | order.canceled | ignored
    order: ProviderOrder | None = None
    external_order_id: str = ""


@dataclass(frozen=True)
class MenuPushItem:
    external_id: str
    name: str
    description: str
    price: int
    category: str
    available: bool


@dataclass
class Credentials:
    webhook_secret: str = ""
    client_id: str = ""
    client_secret: str = ""

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Credentials:
        return cls(
            webhook_secret=str(data.get("webhook_secret", "")),
            client_id=str(data.get("client_id", "")),
            client_secret=str(data.get("client_secret", "")),
        )

    def as_dict(self) -> dict[str, str]:
        return {
            "webhook_secret": self.webhook_secret,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        }


@dataclass
class StatusUpdate:
    external_order_id: str
    status: str  # accepted | denied | preparing | ready | picked_up | canceled
    reason: str = ""


class AggregatorAdapter(Protocol):
    provider: str

    def verify_webhook(
        self,
        *,
        credentials: Credentials,
        method: str,
        path: str,
        body: bytes,
        headers: Mapping[str, str],
    ) -> bool:
        """True only for a correctly signed, fresh request."""
        ...

    def parse_event(self, payload: dict[str, Any]) -> ProviderEvent:
        """Normalise a provider payload. Raises ``ValueError`` when it is malformed."""
        ...

    def send_status(self, *, store_id: str, credentials: Credentials, update: StatusUpdate) -> None:
        """Accept/deny/progress an order at the provider. Raises ``ProviderError``."""
        ...

    def push_menu(
        self, *, store_id: str, credentials: Credentials, items: list[MenuPushItem]
    ) -> None: ...

    def set_item_availability(
        self, *, store_id: str, credentials: Credentials, external_item_id: str, available: bool
    ) -> None: ...
