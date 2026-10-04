"""Synthetic sales history and stored forecasts for ATLAS and VANGUARD tests."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from apps.integrations import registry
from apps.intelligence.atlas.forecast import MODEL_VERSION
from apps.intelligence.models import Forecast
from apps.orders.models import Check, OrderItem


@pytest.fixture
def weather():  # type: ignore[no-untyped-def]
    fake = registry.fake_weather()
    fake.reset()
    yield fake
    fake.reset()


def sold(
    tenant: Any,
    day: date,
    hour: int,
    *,
    covers: int,
    items: list[tuple[Any, int]] = (),  # type: ignore[assignment]
    status: str = "closed",
) -> Check:
    """A check for ``covers`` guests opened at ``hour`` local on business day ``day``."""
    tz = ZoneInfo(tenant.location.timezone)
    number = Check.objects.filter(location=tenant.location, business_day=day).count() + 1
    subtotal = sum(int(i.price) * q for i, q in items)
    check = Check.objects.create(
        organization=tenant.org,
        location=tenant.location,
        number=number,
        business_day=day,
        status=status,
        server=tenant.user("server"),
        covers=covers,
        opened_at=datetime.combine(day, time(hour, 5), tz),
        subtotal=subtotal,
        total=subtotal,
    )
    for item, qty in items:
        OrderItem.objects.create(
            organization=tenant.org,
            check_ref=check,
            item=item,
            name=item.name,
            quantity=qty,
            course="main",
            station="grill",
            status="sent",
            unit_price=item.price,
        )
    return check


def forecast(
    tenant: Any,
    subject: str,
    day: date,
    value: int | str,
    *,
    hour: int | None = None,
    subject_id: Any = None,
) -> Forecast:
    v = Decimal(value)
    return Forecast.objects.create(
        organization=tenant.org,
        location=tenant.location,
        subject=subject,
        subject_id=subject_id,
        day=day,
        hour=hour,
        value=v,
        lower=v * Decimal("0.9"),
        upper=v * Decimal("1.1"),
        model_version=MODEL_VERSION,
    )
