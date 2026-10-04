from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from apps.staff import services

WEEK = date(2026, 10, 5)  # a Monday


def at(tenant: Any, day: int, hour: int, minute: int = 0) -> datetime:
    """Local wall-clock time ``day`` days after WEEK at the tenant's location."""
    tz = ZoneInfo(tenant.location.timezone)
    return datetime.combine(WEEK + timedelta(days=day), time(hour, minute), tz)


def shift(tenant: Any, role: str | None, day: int, start: int, end: int, **extra: Any) -> Any:
    user = tenant.user(role) if role else None
    data = {
        "user_id": user.pk if user else None,
        "role": extra.pop("as_role", role or "server"),
        "starts_at": at(tenant, day, start),
        "ends_at": at(tenant, day, end) if end > start else at(tenant, day + 1, end),
        **extra,
    }
    return services.save_shift(location=tenant.location, data=data, actor=tenant.user("gm"))


def wage(tenant: Any, role: str, cents: int, *, as_role: str | None = None) -> Any:
    return services.set_wage_rate(
        location=tenant.location,
        user_id=tenant.user(role).pk,
        role=as_role or role,
        hourly_rate=cents,
        effective_from=WEEK - timedelta(days=30),
        actor=tenant.user("gm"),
    )
