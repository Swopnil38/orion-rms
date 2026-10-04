"""Business-day logic. A location's operating day ends at its cutoff (e.g. 04:00), not midnight."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo


class HasBusinessDaySettings(Protocol):
    timezone: str
    business_day_cutoff: time


def business_day(location: HasBusinessDaySettings, at: datetime) -> date:
    if at.tzinfo is None:
        raise ValueError("business_day requires an aware datetime")
    local = at.astimezone(ZoneInfo(location.timezone))
    if local.time() < location.business_day_cutoff:
        return local.date() - timedelta(days=1)
    return local.date()


def business_day_bounds(location: HasBusinessDaySettings, day: date) -> tuple[datetime, datetime]:
    """The [start, end) instants of a business day at a location (cutoff to cutoff)."""
    tz = ZoneInfo(location.timezone)
    start = datetime.combine(day, location.business_day_cutoff, tzinfo=tz)
    end = datetime.combine(day + timedelta(days=1), location.business_day_cutoff, tzinfo=tz)
    return start, end
