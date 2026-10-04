"""Realtime subscriptions check the topic's permission at the location (Architecture §7.4)."""

import pytest
import pytest_asyncio
from asgiref.sync import sync_to_async
from channels.testing.websocket import WebsocketCommunicator

from apps.core.consumers import RealtimeConsumer

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.asyncio]


@pytest_asyncio.fixture(autouse=True)
async def _close_thread_connections():
    yield
    from django.db import connections

    await sync_to_async(connections.close_all)()


async def connect(user):
    communicator = WebsocketCommunicator(RealtimeConsumer.as_asgi(), "/ws/")
    communicator.scope["user"] = user
    communicator.scope["session"] = {}
    connected, _ = await communicator.connect()
    assert connected
    return communicator


async def test_subscribe_and_receive_host_events(tenant_a, tenant_b) -> None:
    from apps.floor import services

    host = await connect(tenant_a.user("host"))
    await host.send_json_to(
        {"type": "subscribe", "location_id": str(tenant_a.location.id), "topic": "host"}
    )
    assert (await host.receive_json_from())["type"] == "subscribed"

    outsider = await connect(tenant_b.user("owner"))
    await outsider.send_json_to(
        {"type": "subscribe", "location_id": str(tenant_a.location.id), "topic": "host"}
    )
    assert (await outsider.receive_json_from()) == {
        "type": "error",
        "topic": "host",
        "code": "not_found",
    }

    await sync_to_async(services.save_floor_plan)(location=tenant_a.location, name="Patio")
    message = await host.receive_json_from(timeout=2)
    assert message["type"] == "event" and message["event"] == "floor.changed"
    assert await outsider.receive_nothing()
    await host.disconnect()
    await outsider.disconnect()


async def test_cook_cannot_subscribe_to_host_topic(tenant_a) -> None:
    cook = await connect(tenant_a.user("cook"))
    await cook.send_json_to(
        {"type": "subscribe", "location_id": str(tenant_a.location.id), "topic": "host"}
    )
    assert (await cook.receive_json_from())["type"] == "error"
    await cook.send_json_to(
        {"type": "subscribe", "location_id": str(tenant_a.location.id), "topic": "nope"}
    )
    assert (await cook.receive_json_from())["type"] == "error"
    await cook.disconnect()
