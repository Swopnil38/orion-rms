"""Demo wages, labor rules and a published schedule for the current week."""

from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.utils import timezone

from apps.accounts import selectors as accounts
from apps.core.time import business_day
from apps.staff import selectors, services

WAGES = {  # cents per hour; demo values only
    "server": 1500,
    "cashier": 1500,
    "host": 1500,
    "cook": 2000,
    "chef": 2800,
    "shift_manager": 2400,
    "staff": 1500,
}
SHIFTS = {
    "server": (16, 23),
    "host": (16, 22),
    "cook": (15, 23),
    "chef": (12, 22),
    "cashier": (11, 19),
    "shift_manager": (15, 23),
    "staff": (10, 16),
}


def seed_staff(location: Any) -> None:
    tz = ZoneInfo(location.timezone)
    week = services.monday_of(business_day(location, timezone.now()))
    members = list(accounts.staff_at_location(location))
    gm = next((m.user for m in members if "gm" in m.roles), None)
    for m in members:
        for role in m.roles:
            if role in WAGES and not selectors.wage_rates(location, m.user.pk).filter(role=role):
                services.set_wage_rate(
                    location=location,
                    user_id=m.user.pk,
                    role=role,
                    hourly_rate=WAGES[role],
                    effective_from=week - timedelta(days=28),
                    actor=gm,
                )
    if selectors.week_shifts(location, week):
        return
    services.set_forecast(location=location, week_start=week, forecast_sales=4_200_000)
    for m in members:
        shift_role = next((r for r in sorted(m.roles) if r in SHIFTS), None)
        if shift_role is None:
            continue
        start, end = SHIFTS[shift_role]
        for day in (1, 2, 3, 4, 5):  # Tuesday to Saturday
            d = week + timedelta(days=day)
            services.save_shift(
                location=location,
                data={
                    "user_id": m.user.pk,
                    "role": shift_role,
                    "starts_at": datetime.combine(d, time(start), tz),
                    "ends_at": datetime.combine(d, time(end), tz),
                    "break_minutes": 30,
                },
                actor=gm,
            )
    services.save_shift(
        location=location,
        data={
            "user_id": None,
            "role": "server",
            "starts_at": datetime.combine(week + timedelta(days=6), time(10), tz),
            "ends_at": datetime.combine(week + timedelta(days=6), time(15), tz),
        },
        actor=gm,
    )
    services.publish_week(location=location, week_start=week, actor=gm)
