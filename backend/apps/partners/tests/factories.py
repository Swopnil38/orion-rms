from __future__ import annotations

import json
import uuid
from typing import Any

from rest_framework.test import APIClient

from apps.integrations import signing
from apps.partners import services
from apps.partners.models import PartnerConnection

SECRET = "whsec-test-secret"


def connect(
    tenant: Any,
    provider: str = "ubereats",
    *,
    store_id: str | None = None,
    auto_accept: bool = False,
    secret: str = SECRET,
    options: dict[str, Any] | None = None,
) -> PartnerConnection:
    return services.create_connection(
        location=tenant.location,
        provider=provider,
        store_id=store_id or f"store-{uuid.uuid4().hex[:8]}",
        credentials={"webhook_secret": secret, "client_id": "cid", "client_secret": "csec"},
        enabled=True,
        auto_accept=auto_accept,
        options=options,
    )


def signed(
    client: APIClient,
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    *,
    secret: str = SECRET,
    nonce: str | None = None,
    timestamp: int | None = None,
) -> Any:
    body = json.dumps(payload).encode() if payload is not None else b""
    header = signing.sign(
        secret,
        method=method,
        path=path,
        body=body,
        nonce=nonce or uuid.uuid4().hex,
        timestamp=timestamp,
    )
    return getattr(client, method.lower())(
        path, data=body, content_type="application/json", HTTP_X_ORION_SIGNATURE=header
    )


def order_event(
    *,
    event_id: str | None = None,
    order_id: str | None = None,
    lines: list[dict[str, Any]] | None = None,
    total: int = 2000,
    currency: str = "USD",
    kind: str = "order.created",
) -> dict[str, Any]:
    order_id = order_id or f"ord-{uuid.uuid4().hex[:8]}"
    return {
        "event_id": event_id or f"evt-{uuid.uuid4().hex[:8]}",
        "type": kind,
        "order": {
            "id": order_id,
            "display_id": order_id[-4:],
            "customer": "Sam P.",
            "total": total,
            "currency": currency,
            "items": lines
            if lines is not None
            else [{"id": "ext-soda", "name": "Cola", "quantity": 2}],
        },
    }


def webhook_path(connection: PartnerConnection) -> str:
    return f"/api/v1/webhooks/delivery/{connection.provider}/{connection.store_id}"
