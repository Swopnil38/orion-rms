"""A write is not cancelled when the client disconnects after sending it."""

import asyncio

import pytest

from apps.core.asgi import finish_writes_on_disconnect

pytestmark = pytest.mark.asyncio


def make_receive(messages):
    queue: asyncio.Queue = asyncio.Queue()
    for m in messages:
        queue.put_nowait(m)
    return queue.get


async def test_disconnect_after_body_does_not_end_a_write_early() -> None:
    received: list[str] = []

    async def app(scope, receive, send):
        task = asyncio.create_task(listen(receive))  # what Django does
        await asyncio.sleep(0.05)
        received.append("disconnect-seen" if task.done() else "still-working")
        await asyncio.sleep(0)
        task.cancel()

    async def listen(receive):
        while (await receive())["type"] != "http.disconnect":
            pass

    wrapped = finish_writes_on_disconnect(app)
    messages = [{"type": "http.request", "body": b"{}"}, {"type": "http.disconnect"}]
    await wrapped({"type": "http", "method": "POST"}, make_receive(messages), None)
    assert received == ["still-working"]


async def test_reads_and_early_disconnects_pass_straight_through() -> None:
    seen: list[str] = []

    async def app(scope, receive, send):
        seen.append((await receive())["type"])

    get = finish_writes_on_disconnect(app)
    await get({"type": "http", "method": "GET"}, make_receive([{"type": "http.disconnect"}]), None)
    mid_body = finish_writes_on_disconnect(app)
    await mid_body(
        {"type": "http", "method": "POST"},
        make_receive([{"type": "http.request", "more_body": True}, {"type": "http.disconnect"}]),
        None,
    )
    assert seen == ["http.disconnect", "http.request"]
