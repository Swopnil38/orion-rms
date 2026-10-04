"""AI-ATLAS v1 demand forecast: covers, sales and item counts by day and hour (PRD §5.10).

Method (``atlas-sameweekday-v1``):

1. Baseline: for a target day, take up to the last 8 same weekdays before ``as_of`` on which the
   location traded (any check that was not voided) and that were not holidays. Weight them
   8, 7, … 1, most recent first, and take the weighted mean, per hour and per menu item.
2. Band: the weighted mean absolute deviation of those samples, at least ±10 % of the value.
3. Holiday: multiply by the holiday's factor when the target day is a holiday
   (see ``holidays.py``).
4. Weather (INT-05): a likely-rainy day (≥ 60 % chance) × 0.90; a cold day (max < 5 °C) × 0.92.
   Without coordinates or when the weather service is down, no weather adjustment is made.

Days with no usable history get no forecast rows. Rows are stored in ``intelligence.Forecast``
(replacing earlier rows of this model version for the same days) so accuracy can be measured
against actuals later. Sales are stored as minor units (cents).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db import transaction

from apps.integrations.weather import DailyWeather, daily_forecast
from apps.orders import selectors as orders
from apps.staff import selectors as staff

from ..models import Forecast
from .holidays import holiday_on

MODEL_VERSION = "atlas-sameweekday-v1"
HISTORY_WEEKS = 8
HORIZON_DAYS = 14
MIN_BAND = Decimal("0.10")
RAIN_CHANCE_THRESHOLD = 60  # percent
RAIN_FACTOR = Decimal("0.90")
COLD_THRESHOLD_C = Decimal(5)
COLD_FACTOR = Decimal("0.92")
CENT = Decimal("0.01")
INACTIVE_ITEM_STATUSES = ("removed", "voided")


@dataclass
class History:
    """What happened on each trading day in the window, by local hour."""

    covers: dict[date, dict[int, int]] = field(default_factory=lambda: defaultdict(dict))
    sales: dict[date, int] = field(default_factory=dict)
    items: dict[date, dict[UUID, dict[int, int]]] = field(default_factory=dict)

    @property
    def open_days(self) -> set[date]:
        return set(self.covers)


def load_history(location: Any, start: date, end: date) -> History:
    """Checks and items with business days in [start, end), voids excluded."""
    tz = ZoneInfo(location.timezone)
    history = History()
    covers: dict[date, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    sales: dict[date, int] = defaultdict(int)
    for day, opened_at, n, subtotal, discount in (
        orders.checks_between(location, start, end)
        .prefetch_related(None)
        .exclude(status="voided")
        .values_list("business_day", "opened_at", "covers", "subtotal", "discount_total")
    ):
        covers[day][opened_at.astimezone(tz).hour] += n
        sales[day] += int(subtotal) - int(discount)
    items: dict[date, dict[UUID, dict[int, int]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(int))
    )
    for day, opened_at, item_id, qty in (
        orders.items_between(location, start, end)
        .exclude(status__in=INACTIVE_ITEM_STATUSES)
        .exclude(check_ref__status="voided")
        .values_list("check_ref__business_day", "check_ref__opened_at", "item_id", "quantity")
    ):
        items[day][item_id][opened_at.astimezone(tz).hour] += qty
    history.covers = {d: dict(h) for d, h in covers.items()}
    history.sales = dict(sales)
    history.items = {d: {i: dict(h) for i, h in rows.items()} for d, rows in items.items()}
    return history


@dataclass(frozen=True)
class Estimate:
    value: Decimal
    lower: Decimal
    upper: Decimal

    def scaled(self, factor: Decimal) -> Estimate:
        return Estimate(
            (self.value * factor).quantize(CENT),
            (self.lower * factor).quantize(CENT),
            (self.upper * factor).quantize(CENT),
        )


def weighted(samples: list[tuple[int, Decimal]]) -> Estimate:
    """Weighted mean with a ± band of the weighted mean absolute deviation (≥ 10 %)."""
    total_w = Decimal(sum(w for w, _ in samples))
    mean: Decimal = sum((w * x for w, x in samples), Decimal(0)) / total_w
    mad: Decimal = sum((w * abs(x - mean) for w, x in samples), Decimal(0)) / total_w
    band = mad if mad > mean * MIN_BAND else mean * MIN_BAND
    lower = mean - band if mean > band else Decimal(0)
    return Estimate(mean, lower, mean + band)


def baseline_days(history: History, target: date, as_of: date) -> list[tuple[int, date]]:
    """(weight, day) for up to 8 trading, non-holiday same weekdays before ``as_of``."""
    days: list[date] = []
    day = target - timedelta(days=7 * ((target - as_of).days // 7 + 1))
    while len(days) < HISTORY_WEEKS and day >= as_of - timedelta(weeks=HISTORY_WEEKS):
        if day in history.open_days and holiday_on(day) is None:
            days.append(day)
        day -= timedelta(days=7)
    return [(HISTORY_WEEKS - i, d) for i, d in enumerate(days)]


def weather_factor(weather: DailyWeather | None) -> tuple[Decimal, list[str]]:
    factor, reasons = Decimal(1), list[str]()
    if weather is None:
        return factor, reasons
    if (weather.precipitation_probability or 0) >= RAIN_CHANCE_THRESHOLD:
        factor *= RAIN_FACTOR
        reasons.append(f"{weather.precipitation_probability}% chance of rain")
    if weather.temp_max_c is not None and weather.temp_max_c < COLD_THRESHOLD_C:
        factor *= COLD_FACTOR
        reasons.append(f"cold (high {weather.temp_max_c:.0f} °C)")
    return factor, reasons


def coordinates(location: Any) -> tuple[Decimal | None, Decimal | None]:
    """The location's coordinates, else the labor geofence centre (same place)."""
    if location.latitude is not None and location.longitude is not None:
        return location.latitude, location.longitude
    rules = staff.labor_settings(location)
    return rules.geofence_lat, rules.geofence_lng


def _rows_for_day(
    location: Any,
    history: History,
    target: date,
    as_of: date,
    weather: DailyWeather | None,
) -> list[Forecast]:
    basis = baseline_days(history, target, as_of)
    if not basis:
        return []
    holiday = holiday_on(target)
    w_factor, w_reasons = weather_factor(weather)
    factor = w_factor * (holiday[2] if holiday else Decimal(1))
    inputs = {
        "method": "weighted same-weekday mean",
        "days": [d.isoformat() for _, d in basis],
        "weights": [w for w, _ in basis],
        "holiday": holiday[1] if holiday else None,
        "holiday_factor": str(holiday[2]) if holiday else "1",
        "weather": (
            {
                "temp_max_c": None if weather.temp_max_c is None else str(weather.temp_max_c),
                "precipitation_probability": weather.precipitation_probability,
            }
            if weather
            else None
        ),
        "weather_factor": str(w_factor),
        "weather_reasons": w_reasons,
        "factor": str(factor),
    }
    common = {
        "organization_id": location.organization_id,
        "location": location,
        "day": target,
        "model_version": MODEL_VERSION,
    }
    rows: list[Forecast] = []

    def add(subject: str, est: Estimate, *, hour: int | None = None, sid: Any = None) -> None:
        e = est.scaled(factor)
        rows.append(
            Forecast(
                subject=subject,
                subject_id=sid,
                hour=hour,
                value=e.value,
                lower=e.lower,
                upper=e.upper,
                inputs=inputs if hour is None and sid is None else {"factor": str(factor)},
                **common,
            )
        )

    hours = sorted({h for _, d in basis for h in history.covers[d]})
    for h in hours:
        add(
            "covers",
            weighted([(w, Decimal(history.covers[d].get(h, 0))) for w, d in basis]),
            hour=h,
        )
    add("covers", weighted([(w, Decimal(sum(history.covers[d].values()))) for w, d in basis]))
    add("sales", weighted([(w, Decimal(history.sales.get(d, 0))) for w, d in basis]))
    item_ids = {i for _, d in basis for i in history.items.get(d, {})}
    for item_id in sorted(item_ids, key=str):
        per_day = [(w, history.items.get(d, {}).get(item_id, {})) for w, d in basis]
        add(
            "item",
            weighted([(w, Decimal(sum(hrs.values()))) for w, hrs in per_day]),
            sid=item_id,
        )
        for h in sorted({h for _, hrs in per_day for h in hrs}):
            add(
                "item",
                weighted([(w, Decimal(hrs.get(h, 0))) for w, hrs in per_day]),
                hour=h,
                sid=item_id,
            )
    return rows


@transaction.atomic
def generate_forecasts(location: Any, as_of: date, *, days: int = HORIZON_DAYS) -> int:
    """Forecast ``days`` business days from ``as_of`` (inclusive) using history before it.
    Returns rows stored. Re-running replaces this model version's rows for those days."""
    targets = [as_of + timedelta(days=i) for i in range(days)]
    history = load_history(location, as_of - timedelta(weeks=HISTORY_WEEKS), as_of)
    lat, lng = coordinates(location)
    weather = daily_forecast(latitude=lat, longitude=lng, start=targets[0], end=targets[-1])
    rows: list[Forecast] = []
    for target in targets:
        rows.extend(_rows_for_day(location, history, target, as_of, weather.get(target)))
    Forecast.objects.filter(
        organization_id=location.organization_id,
        location=location,
        day__in=targets,
        model_version=MODEL_VERSION,
    ).delete()
    Forecast.objects.bulk_create(rows, batch_size=1000)
    return len(rows)
