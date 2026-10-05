"""In-memory aggregator for tests and local development (never touches the network)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .. import signing
from .base import (
    Credentials,
    MenuPushItem,
    ProviderError,
    ProviderEvent,
    ProviderLine,
    ProviderModifier,
    ProviderOrder,
    StatusUpdate,
)


def parse_generic_event(payload: dict[str, Any]) -> ProviderEvent:
    """The payload shape both the fake and the live adapters normalise to.

    ``{"event_id", "type", "order": {"id", "display_id", "customer", "total", "currency",
    "notes", "items": [{"id", "name", "quantity", "notes", "modifiers": [{"id", "name",
    "quantity"}]}]}}``. Raises ``ValueError`` on a malformed body (never a partial order) and on
    a non-integer total (money is integer minor units).
    """
    try:
        event_id = str(payload["event_id"])
        kind = str(payload["type"])
    except (KeyError, TypeError):
        raise ValueError("malformed event") from None
    if not event_id:
        raise ValueError("malformed event")
    order = payload.get("order")
    if kind == "order.canceled":
        if not isinstance(order, dict) or not order.get("id"):
            raise ValueError("malformed event")
        return ProviderEvent(event_id=event_id, kind=kind, external_order_id=str(order["id"]))
    if kind != "order.created":
        return ProviderEvent(event_id=event_id, kind="ignored")
    if (
        not isinstance(order, dict)
        or not order.get("id")
        or not isinstance(order.get("items"), list)
        or not order["items"]
    ):
        raise ValueError("malformed event")
    lines = []
    for raw in order["items"]:
        if not isinstance(raw, dict) or not raw.get("id"):
            raise ValueError("malformed event")
        quantity = raw.get("quantity", 1)
        if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity < 1:
            raise ValueError("malformed event")
        mods = []
        for m in raw.get("modifiers", []):
            if not isinstance(m, dict) or not m.get("id"):
                raise ValueError("malformed event")
            mods.append(
                ProviderModifier(
                    external_id=str(m["id"]),
                    name=str(m.get("name", "")),
                    quantity=int(m.get("quantity", 1)),
                )
            )
        lines.append(
            ProviderLine(
                external_id=str(raw["id"]),
                name=str(raw.get("name", "")),
                quantity=quantity,
                modifiers=tuple(mods),
                notes=str(raw.get("notes", "")),
            )
        )
    total = order.get("total", 0)
    if not isinstance(total, int) or isinstance(total, bool):
        raise ValueError("malformed event")
    parsed = ProviderOrder(
        external_id=str(order["id"]),
        display_id=str(order.get("display_id", order["id"])),
        customer_name=str(order.get("customer", "")),
        total=total,
        currency=str(order.get("currency", "USD")),
        lines=tuple(lines),
        notes=str(order.get("notes", "")),
        scheduled_for=str(order.get("scheduled_for", "")),
    )
    return ProviderEvent(
        event_id=event_id, kind=kind, order=parsed, external_order_id=parsed.external_id
    )


@dataclass
class FakeAggregator:
    provider: str
    statuses: list[tuple[str, StatusUpdate]] = field(default_factory=list)
    menus: list[tuple[str, list[MenuPushItem]]] = field(default_factory=list)
    availability: list[tuple[str, str, bool]] = field(default_factory=list)
    fail_next: int = 0  # the next N outbound calls raise ProviderError

    def reset(self) -> None:
        self.statuses.clear()
        self.menus.clear()
        self.availability.clear()
        self.fail_next = 0

    def _maybe_fail(self) -> None:
        if self.fail_next > 0:
            self.fail_next -= 1
            raise ProviderError("provider unavailable")

    def verify_webhook(
        self,
        *,
        credentials: Credentials,
        method: str,
        path: str,
        body: bytes,
        headers: Mapping[str, str],
    ) -> bool:
        try:
            signing.verify(
                credentials.webhook_secret,
                header=headers.get(signing.HEADER, ""),
                method=method,
                path=path,
                body=body,
            )
        except signing.SignatureError:
            return False
        return True

    def parse_event(self, payload: dict[str, Any]) -> ProviderEvent:
        return parse_generic_event(payload)

    def send_status(self, *, store_id: str, credentials: Credentials, update: StatusUpdate) -> None:
        self._maybe_fail()
        self.statuses.append((store_id, update))

    def push_menu(
        self, *, store_id: str, credentials: Credentials, items: list[MenuPushItem]
    ) -> None:
        self._maybe_fail()
        self.menus.append((store_id, items))

    def set_item_availability(
        self, *, store_id: str, credentials: Credentials, external_item_id: str, available: bool
    ) -> None:
        self._maybe_fail()
        self.availability.append((store_id, external_item_id, available))
