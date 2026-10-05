"""Demo public API key, webhook endpoint and accounting connection (INT-10, FIN-06).

Everything runs against the fake adapters: no webhook leaves the machine and no accounting
service is called. The API key is only readable at creation, so it is printed on first seed.
"""

from __future__ import annotations

import contextlib
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.utils import timezone

from apps.accounting import selectors as accounting_selectors
from apps.accounting import services as accounting
from apps.accounts.models import User
from apps.core import errors
from apps.core.time import business_day
from apps.integrations.accounting import FAKE_CODE
from apps.publicapi import selectors as publicapi_selectors
from apps.publicapi import services as publicapi

KEY_NAME = "Demo reporting key"
HOOK_URL = "https://example.com/orion-demo-hook"
MAPPING = {
    "tender:cash": "1000",
    "tender:card": "1010",
    "tender:external": "1020",
    "tender:house": "1200",
    "inventory": "1300",
    "tax": "2100",
    "tips": "2200",
    "sales:*": "4000",
    "service_charge": "4090",
    "refunds": "4100",
    "cogs": "5000",
    "rounding": "6990",
}


def seed_integrations(org: Any, location: Any, *, actor: User | None) -> list[str]:
    """Returns lines for the seed command to print."""
    notes: list[str] = []
    if actor is None:
        return notes
    if not publicapi_selectors.api_keys(org).filter(name=KEY_NAME).exists():
        _, plaintext = publicapi.create_api_key(
            organization=org,
            name=KEY_NAME,
            scopes=["menu:read", "checks:read", "sales:read", "inventory:read"],
            actor=actor,
        )
        notes.append(f"Public API key (shown once): {plaintext}")
    if settings.INTEGRATIONS_MODE != "fake":
        return notes
    if not publicapi_selectors.endpoints(org).filter(url=HOOK_URL).exists():
        publicapi.create_endpoint(
            organization=org,
            url=HOOK_URL,
            event_types=["check.closed", "payment.succeeded"],
            description="Demo receiver",
            actor=actor,
        )
    if accounting_selectors.connection(org) is None:
        _, state = accounting.authorize_url(organization=org, provider="qbo")
        accounting.connect(
            organization=org,
            provider="qbo",
            code=FAKE_CODE,
            state=state,
            tenant_id="demo-realm",
            actor=actor,
        )
        accounting.save_mapping(
            organization=org,
            entries=[{"key": k, "account_id": v} for k, v in MAPPING.items()],
            actor=actor,
        )
    yesterday = business_day(location, timezone.now()) - timedelta(days=1)
    # A DomainError here is e.g. a check left open yesterday: the reconciliation screen shows it.
    with contextlib.suppress(errors.DomainError):
        accounting.sync_day(location=location, day=yesterday, actor=actor)
    return notes
