from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from .base import DailyWeather

DEFAULT_TEMP_C = Decimal(18)
DEFAULT_RAIN_PERCENT = 10


@dataclass
class FakeWeather:
    """Deterministic weather for tests and local development.

    Every day is mild and dry (18 °C, 10 % chance of rain) so forecasts are unadjusted, unless
    a test pins a day with :meth:`set`. :meth:`reset` clears the pins.
    """

    overrides: dict[date, DailyWeather] = field(default_factory=dict)
    calls: int = 0

    def set(self, day: date, *, temp_max_c: Decimal | int, precipitation_probability: int) -> None:
        self.overrides[day] = DailyWeather(day, Decimal(temp_max_c), precipitation_probability)

    def reset(self) -> None:
        self.overrides.clear()
        self.calls = 0

    def daily(
        self, *, latitude: Decimal, longitude: Decimal, start: date, end: date
    ) -> list[DailyWeather]:
        self.calls += 1
        out = []
        day = start
        while day <= end:
            out.append(
                self.overrides.get(day) or DailyWeather(day, DEFAULT_TEMP_C, DEFAULT_RAIN_PERCENT)
            )
            day += timedelta(days=1)
        return out
