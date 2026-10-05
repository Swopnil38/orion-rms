from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.utils import timezone

from apps.floor import services as floor
from apps.public import services, tokens
from apps.public.models import PublicSettings


def public_setup(tenant: Any, slug: str = "alpha-eats", **extra: Any) -> PublicSettings:
    """Turn on booking and QR ordering/pay for a tenant's location (through the service)."""
    data: dict[str, Any] = {
        "public_slug": slug,
        "booking_enabled": True,
        "qr_ordering_enabled": True,
        "qr_payment_enabled": True,
        "cancellation_policy": "Free cancellation up to 24 hours before.",
        **extra,
    }
    return services.update_settings(location=tenant.location, data=data, actor=tenant.user("gm"))


def start_at(tenant: Any, *, days: int = 2, hour: int = 19, minute: int = 0) -> datetime:
    """A bookable local start time ``days`` ahead (on the 30-minute grid)."""
    tz = ZoneInfo(tenant.location.timezone)
    day = (timezone.now().astimezone(tz) + timedelta(days=days)).date()
    return datetime.combine(day, time(hour, minute), tzinfo=tz)


def booking_body(tenant: Any, **extra: Any) -> dict[str, Any]:
    return {
        "starts_at": start_at(tenant).isoformat(),
        "party_size": 2,
        "name": "Dana Guest",
        "phone": "+15557770001",
        "email": "dana@example.test",
        **extra,
    }


def seat(tenant: Any, table: Any, *, covers: int = 2, server: bool = True) -> Any:
    return floor.seat(
        location=tenant.location,
        table_ids=[table.id],
        covers=covers,
        server_id=tenant.user("server").id if server else None,
    )


def table_token(tenant: Any, table: Any) -> str:
    return services.table_qr_token(location=tenant.location, table=table)


def booking_token_for(location_id: Any, reservation_id: Any, *, days: int = 1) -> str:
    return tokens.issue_booking_token(
        location_id=location_id,
        reservation_id=reservation_id,
        expires_at=timezone.now() + timedelta(days=days),
    )
