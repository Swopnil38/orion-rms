"""Broadcasting is best-effort and must never abort a request that already committed."""

import asyncio
from unittest import mock

import pytest

from apps.core import realtime

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("error", [RuntimeError("redis down"), asyncio.CancelledError()])
def test_broadcast_failure_or_client_disconnect_does_not_propagate(error: BaseException) -> None:
    layer = mock.Mock()
    layer.group_send = mock.AsyncMock(side_effect=error)
    with mock.patch.object(realtime, "get_channel_layer", return_value=layer):
        realtime.broadcast("loc-1", "host", "floor.changed")  # runs on commit; must not raise
