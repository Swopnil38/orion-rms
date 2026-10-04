"""The single realtime socket (Architecture §7.4).

Messages from the client:
- ``{"type": "ping"}`` → ``{"type": "pong"}``
- ``{"type": "subscribe", "location_id": ..., "topic": "kds"}`` → ``subscribed`` or ``error``

The server checks the topic's permission at that location with the same resolver the REST API
uses (PIN sessions stay bound to their device's location).
"""

from types import SimpleNamespace
from typing import Any

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.conf import settings

from . import access, realtime


class RealtimeConsumer(AsyncJsonWebsocketConsumer):
    groups: list[str] = []

    async def connect(self) -> None:
        user = self.scope.get("user")
        has_device = bool((self.scope.get("cookies") or {}).get(settings.ORION_DEVICE_COOKIE))
        if (user is None or not user.is_authenticated) and not has_device:
            await self.close(code=4401)
            return
        self.joined: set[str] = set()
        await self.accept()

    async def disconnect(self, code: int) -> None:
        for group in getattr(self, "joined", set()):
            await self.channel_layer.group_discard(group, self.channel_name)

    async def receive_json(self, content: Any, **kwargs: Any) -> None:
        if not isinstance(content, dict):
            return
        kind = content.get("type")
        if kind == "ping":
            await self.send_json({"type": "pong"})
        elif kind == "subscribe":
            await self._subscribe(
                str(content.get("location_id", "")), str(content.get("topic", ""))
            )

    async def _subscribe(self, location_id: str, topic: str) -> None:
        permission = realtime.topic_permission(topic)
        allowed = permission is not None and await self._allowed(location_id, permission)
        if not allowed:
            await self.send_json({"type": "error", "topic": topic, "code": "not_found"})
            return
        group = realtime.group_name(location_id, topic)
        await self.channel_layer.group_add(group, self.channel_name)
        self.joined.add(group)
        await self.send_json({"type": "subscribed", "topic": topic, "location_id": location_id})

    @database_sync_to_async
    def _allowed(self, location_id: str, permission: str) -> bool:
        user = self.scope.get("user")
        shim = SimpleNamespace(
            user=user,
            _request=SimpleNamespace(
                session=self.scope.get("session", {}), COOKIES=self.scope.get("cookies") or {}
            ),
        )
        if user is not None and user.is_authenticated:
            ctx = access.resolve(shim, location_id)  # type: ignore[arg-type]
        else:
            ctx = access.resolve_device(shim, location_id)
        return ctx is not None and permission in ctx.permissions

    async def realtime_event(self, message: dict[str, Any]) -> None:
        await self.send_json(
            {
                "type": "event",
                "topic": message["topic"],
                "event": message["event"],
                "data": message["data"],
            }
        )
