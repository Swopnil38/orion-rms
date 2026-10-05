from __future__ import annotations

from typing import Any

import pytest
from django.core.cache import cache

from apps.integrations import registry
from apps.menu.tests.factories import make_menu


@pytest.fixture(autouse=True)
def fake_accounting() -> Any:
    """The in-memory QuickBooks/Xero, emptied before and after every test."""
    for provider in ("qbo", "xero"):
        registry.fake_accounting(provider).reset()
    cache.clear()
    yield registry.fake_accounting("qbo")
    for provider in ("qbo", "xero"):
        registry.fake_accounting(provider).reset()


@pytest.fixture
def menu(tenant_a: Any) -> Any:
    return make_menu(tenant_a)
