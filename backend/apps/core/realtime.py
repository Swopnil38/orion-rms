"""Realtime fan-out over Channels (Architecture §7.4).

Services call ``broadcast(location_id, topic, type, data)``; the message goes out after commit
to the group ``loc.<location_id>.<topic>``. Clients subscribe over the single ``/ws/`` socket;
each topic requires a permission at that location, registered by the owning app.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from uuid import UUID

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction

logger = logging.getLogger(__name__)

_topics: dict[str, str] = {}


def register_topic(topic: str, permission: str) -> None:
    _topics[topic] = permission


def topic_permission(topic: str) -> str | None:
    return _topics.get(topic)


def group_name(location_id: UUID | str, topic: str) -> str:
    return f"loc.{location_id}.{topic}"


def _jsonable(data: Any) -> Any:
    import json

    return json.loads(json.dumps(data, cls=DjangoJSONEncoder))


def broadcast(
    location_id: UUID | str, topic: str, type_: str, data: dict[str, Any] | None = None
) -> None:
    payload = {
        "type": "realtime.event",
        "topic": topic,
        "event": type_,
        "data": _jsonable(data or {}),
    }

    def send() -> None:
        layer = get_channel_layer()
        if layer is None:
            return
        try:
            async_to_sync(layer.group_send)(group_name(location_id, topic), payload)
        except (Exception, asyncio.CancelledError):
            # Realtime is best-effort; clients refetch on reconnect. CancelledError is a
            # BaseException that async_to_sync raises here when the client disconnects mid-request
            # (e.g. a page reload). It must not abort the request after its transaction has
            # committed, or the idempotency record is never completed and the key stays stuck.
            logger.exception("realtime broadcast failed", extra={"topic": topic})

    transaction.on_commit(send)
