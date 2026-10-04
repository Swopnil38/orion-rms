from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import httpx

from .base import DailyWeather

URL = "https://api.open-meteo.com/v1/forecast"


def parse(payload: dict[str, Any]) -> list[DailyWeather]:
    """Open-Meteo's ``daily`` block → one row per day."""
    daily = payload.get("daily") or {}
    days = daily.get("time") or []
    temps = daily.get("temperature_2m_max") or [None] * len(days)
    rain = daily.get("precipitation_probability_max") or [None] * len(days)
    return [
        DailyWeather(
            day=date.fromisoformat(d),
            temp_max_c=None if t is None else Decimal(str(t)),
            precipitation_probability=None if p is None else int(p),
        )
        for d, t, p in zip(days, temps, rain, strict=False)
    ]


class OpenMeteoWeather:
    """Open-Meteo's free forecast API (no key needed). 10 s timeout; callers treat any error as
    "no weather data"."""

    def __init__(self, base_url: str = URL) -> None:
        self.base_url = base_url

    def daily(
        self, *, latitude: Decimal, longitude: Decimal, start: date, end: date
    ) -> list[DailyWeather]:
        response = httpx.get(
            self.base_url,
            params={
                "latitude": str(latitude),
                "longitude": str(longitude),
                "daily": "temperature_2m_max,precipitation_probability_max",
                "temperature_unit": "celsius",
                "timezone": "auto",
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
            },
            timeout=10,
        )
        response.raise_for_status()
        return parse(response.json())
