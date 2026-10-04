from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from apps.integrations import registry


@pytest.fixture
def weather() -> Iterator[Any]:
    fake = registry.fake_weather()
    fake.reset()
    yield fake
    fake.reset()
