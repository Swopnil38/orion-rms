from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DailyWeather:
    day: date
    temp_max_c: Decimal | None  # daily maximum air temperature, °C
    precipitation_probability: int | None  # daily maximum chance of rain, 0..100 %


class WeatherProvider(Protocol):
    def daily(
        self, *, latitude: Decimal, longitude: Decimal, start: date, end: date
    ) -> list[DailyWeather]:
        """Forecast for each day in [start, end] (inclusive). Raises on failure."""
        ...


def daily_forecast(
    *, latitude: Decimal | None, longitude: Decimal | None, start: date, end: date
) -> dict[date, DailyWeather]:
    """Weather by day, or an empty dict when the location has no coordinates or the provider
    fails. A forecast must never fail because the weather service is down."""
    if latitude is None or longitude is None:
        return {}
    from apps.integrations import registry

    try:
        rows = registry.weather().daily(
            latitude=latitude, longitude=longitude, start=start, end=end
        )
    except Exception:  # any provider failure means "no weather adjustment"
        logger.warning("weather forecast unavailable", exc_info=True)
        return {}
    return {r.day: r for r in rows}
