"""Demo Bistro public guest surfaces (FOH-05 online booking, FOH-06 QR table ordering)."""

from __future__ import annotations

from typing import Any

from apps.accounts.models import User
from apps.public import selectors, services

DEMO_SLUG = "demo-bistro"


def seed_public(location: Any) -> None:
    existing = selectors.settings_for_location(location)
    if existing is not None and existing.public_slug:
        return
    gm = User.objects.filter(email="gm@demo.orion.local").first()
    services.update_settings(
        location=location,
        actor=gm,
        data={
            "public_slug": DEMO_SLUG,
            "booking_enabled": True,
            "booking_party_size_max": 6,
            "cancellation_policy": "Free cancellation or changes up to 24 hours before.",
            "qr_ordering_enabled": True,
            "qr_payment_enabled": True,
            "qr_auto_send": False,  # guest orders wait for a server to confirm
        },
    )
