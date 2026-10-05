"""ASGI helpers.

Django cancels the request task when the client disconnects. For a write that is not a safe
operation, that can interrupt the Idempotency-Key bookkeeping after the work has already
committed (a page reload or a dropped connection mid-request), leaving the key "in progress"
forever so the client's replay can never learn the outcome. Writes therefore run to completion;
the response is simply discarded, and a replay with the same key returns it.
"""

from __future__ import annotations

import asyncio
from typing import Any

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def finish_writes_on_disconnect(app: Any) -> Any:
    async def wrapper(scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope.get("method", "GET").upper() in SAFE_METHODS:
            await app(scope, receive, send)
            return

        finished = asyncio.Event()
        body_complete = False

        async def guarded_receive() -> dict[str, Any]:
            nonlocal body_complete
            message: dict[str, Any] = await receive()
            if message["type"] == "http.request" and not message.get("more_body", False):
                body_complete = True
            elif message["type"] == "http.disconnect" and body_complete:
                await finished.wait()  # hold the disconnect until the handler is done
            return message

        try:
            await app(scope, guarded_receive, send)
        finally:
            finished.set()

    return wrapper
