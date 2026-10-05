from __future__ import annotations

from typing import Any

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.integrations import registry
from apps.menu.tests.factories import make_menu
from apps.publicapi import services
from apps.publicapi.services import SCOPES

HOOK = "https://hooks.example.test/orion"


@pytest.fixture(autouse=True)
def transport() -> Any:
    """The recording webhook transport, emptied before and after every test."""
    t = registry.fake_webhook_transport()
    t.reset()
    cache.clear()  # rate-limit counters
    yield t
    t.reset()


@pytest.fixture
def menu(tenant_a: Any) -> Any:
    return make_menu(tenant_a)


@pytest.fixture
def make_key(tenant_a: Any) -> Any:
    def _make(
        tenant: Any = None, scopes: Any = SCOPES, rate: int = 60, **kw: Any
    ) -> tuple[Any, str]:
        tenant = tenant or tenant_a
        return services.create_api_key(
            organization=tenant.org,
            name="Test key",
            scopes=list(scopes),
            rate_limit_per_minute=rate,
            actor=tenant.user("owner"),
            **kw,
        )

    return _make


def bearer(plaintext: str) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {plaintext}")
    return client


@pytest.fixture
def endpoint(tenant_a: Any) -> Any:
    ep, secret = services.create_endpoint(
        organization=tenant_a.org,
        url=HOOK,
        event_types=list(services.EVENT_TYPES),
        actor=tenant_a.user("owner"),
    )
    ep.plain_secret = secret
    return ep
