"""Holiday demand adjustment for ATLAS (PRD §5.10).

A small built-in calendar of US dates that move restaurant demand, with a multiplier for each.
The multipliers are starting points for a typical full-service restaurant, not facts about any
one location; ``ATLAS_HOLIDAY_FACTORS`` (settings) overrides them by key, and
``ATLAS_HOLIDAY_CALENDAR = "none"`` turns the adjustment off. Holidays in the history window are
left out of the same-weekday baseline so one odd day does not drag down a normal week.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings

# key → (label, demand multiplier)
US_FACTORS: dict[str, tuple[str, str]] = {
    "new_years_day": ("New Year's Day", "0.85"),
    "valentines_day": ("Valentine's Day", "1.30"),
    "mothers_day": ("Mother's Day", "1.25"),
    "memorial_day": ("Memorial Day", "0.90"),
    "independence_day": ("Independence Day", "0.80"),
    "labor_day": ("Labor Day", "0.90"),
    "thanksgiving": ("Thanksgiving", "0.50"),
    "christmas_eve": ("Christmas Eve", "0.70"),
    "christmas_day": ("Christmas Day", "0.30"),
    "new_years_eve": ("New Year's Eve", "1.20"),
}


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """The n-th (1-based) ``weekday`` (0 = Monday) of a month."""
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> date:
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    last = nxt - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def us_holidays(year: int) -> dict[date, str]:
    return {
        date(year, 1, 1): "new_years_day",
        date(year, 2, 14): "valentines_day",
        _nth_weekday(year, 5, 6, 2): "mothers_day",
        _last_weekday(year, 5, 0): "memorial_day",
        date(year, 7, 4): "independence_day",
        _nth_weekday(year, 9, 0, 1): "labor_day",
        _nth_weekday(year, 11, 3, 4): "thanksgiving",
        date(year, 12, 24): "christmas_eve",
        date(year, 12, 25): "christmas_day",
        date(year, 12, 31): "new_years_eve",
    }


def holiday_on(day: date) -> tuple[str, str, Decimal] | None:
    """(key, label, multiplier) when ``day`` is a holiday in the configured calendar."""
    if getattr(settings, "ATLAS_HOLIDAY_CALENDAR", "us") != "us":
        return None
    key = us_holidays(day.year).get(day)
    if key is None:
        return None
    label, factor = US_FACTORS[key]
    override = getattr(settings, "ATLAS_HOLIDAY_FACTORS", {}).get(key)
    return key, label, Decimal(str(override if override is not None else factor))
