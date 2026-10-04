from __future__ import annotations

from typing import Any

import pytest
from django.core.cache import cache

from apps.integrations import llm


@pytest.fixture(autouse=True)
def fake() -> Any:
    """The scriptable fake LLM, emptied before and after every test."""
    client = llm.fake_llm()
    client.reset()
    cache.clear()  # throttle counters
    yield client
    client.reset()
