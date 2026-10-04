"""AI-ATLAS forecast (PRD §5.10) and the INT-05 weather adjustment."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.test import override_settings
from freezegun import freeze_time

from apps.integrations.weather.open_meteo import parse
from apps.intelligence.atlas import forecast as atlas
from apps.intelligence.atlas.holidays import holiday_on, us_holidays
from apps.intelligence.models import Forecast
from apps.menu.tests.factories import make_menu
from apps.staff import services as staff
from apps.tenancy import services as tenancy

from .factories import sold

pytestmark = pytest.mark.django_db

AS_OF = date(2026, 10, 5)  # a Monday
TUESDAY = date(2026, 10, 6)


def rows(tenant, subject, day, **kw):  # type: ignore[no-untyped-def]
    return Forecast.objects.filter(location=tenant.location, subject=subject, day=day, **kw)


def eight_tuesdays(tenant, menu, recent_covers=20, others=10):  # type: ignore[no-untyped-def]
    """Same-weekday history: the most recent Tuesday is busier than the seven before it."""
    for k in range(1, 9):
        day = TUESDAY - timedelta(days=7 * k)
        n = recent_covers if k == 1 else others
        sold(tenant, day, 19, covers=n, items=[(menu.burger, n // 2)])


def test_ai_atlas_covers_are_a_weighted_same_weekday_average_recent_first(tenant_a) -> None:
    menu = make_menu(tenant_a)
    eight_tuesdays(tenant_a, menu)
    atlas.generate_forecasts(tenant_a.location, AS_OF)
    day = rows(tenant_a, "covers", TUESDAY, hour__isnull=True).get()
    # weights 8..1: (8 × 20 + (7+6+…+1) × 10) / 36 = 440 / 36
    assert day.value == Decimal("12.22")
    assert day.lower < day.value < day.upper
    assert day.inputs["weights"] == [8, 7, 6, 5, 4, 3, 2, 1]
    assert day.inputs["days"][0] == "2026-09-29"
    hour = rows(tenant_a, "covers", TUESDAY, hour=19).get()
    assert hour.value == day.value
    assert day.model_version == atlas.MODEL_VERSION


def test_ai_atlas_item_forecast_by_day_and_hour(tenant_a) -> None:
    menu = make_menu(tenant_a)
    eight_tuesdays(tenant_a, menu, recent_covers=10, others=10)
    atlas.generate_forecasts(tenant_a.location, AS_OF)
    item_day = rows(tenant_a, "item", TUESDAY, subject_id=menu.burger.id, hour__isnull=True).get()
    item_hour = rows(tenant_a, "item", TUESDAY, subject_id=menu.burger.id, hour=19).get()
    assert item_day.value == item_hour.value == Decimal("5.00")
    # No variation in history: the band is the 10 % minimum.
    assert (item_day.lower, item_day.upper) == (Decimal("4.50"), Decimal("5.50"))
    assert not rows(tenant_a, "item", TUESDAY, subject_id=menu.fries.id).exists()


def test_ai_atlas_sales_forecast_is_in_minor_units(tenant_a) -> None:
    menu = make_menu(tenant_a)
    eight_tuesdays(tenant_a, menu, recent_covers=4, others=4)
    atlas.generate_forecasts(tenant_a.location, AS_OF)
    sales = rows(tenant_a, "sales", TUESDAY).get()
    assert sales.value == Decimal(2 * 1650)


def test_ai_atlas_skips_voided_checks_and_days_without_history(tenant_a) -> None:
    menu = make_menu(tenant_a)
    eight_tuesdays(tenant_a, menu, recent_covers=10, others=10)
    sold(tenant_a, TUESDAY - timedelta(days=7), 20, covers=50, status="voided")
    atlas.generate_forecasts(tenant_a.location, AS_OF)
    assert rows(tenant_a, "covers", TUESDAY, hour__isnull=True).get().value == Decimal("10.00")
    assert not rows(tenant_a, "covers", TUESDAY, hour=20).exists()
    assert not rows(tenant_a, "covers", AS_OF + timedelta(days=2)).exists()  # no Wednesdays


def test_ai_atlas_regenerating_replaces_rows_instead_of_duplicating(tenant_a) -> None:
    menu = make_menu(tenant_a)
    eight_tuesdays(tenant_a, menu)
    first = atlas.generate_forecasts(tenant_a.location, AS_OF)
    second = atlas.generate_forecasts(tenant_a.location, AS_OF)
    assert first == second > 0
    assert Forecast.objects.filter(location=tenant_a.location).count() == first


def test_ai_atlas_forecasts_two_weeks_ahead_from_the_same_history(tenant_a) -> None:
    menu = make_menu(tenant_a)
    eight_tuesdays(tenant_a, menu)
    atlas.generate_forecasts(tenant_a.location, AS_OF)
    later = rows(tenant_a, "covers", TUESDAY + timedelta(days=7), hour__isnull=True).get()
    assert later.value == Decimal("12.22")
    assert not rows(tenant_a, "covers", AS_OF + timedelta(days=14)).exists()


def test_ai_atlas_us_holiday_calendar() -> None:
    h = us_holidays(2026)
    assert h[date(2026, 11, 26)] == "thanksgiving"
    assert h[date(2026, 9, 7)] == "labor_day"
    assert h[date(2026, 5, 25)] == "memorial_day"
    assert h[date(2026, 5, 10)] == "mothers_day"
    assert holiday_on(date(2026, 11, 26))[2] == Decimal("0.50")  # type: ignore[index]
    with override_settings(ATLAS_HOLIDAY_FACTORS={"thanksgiving": "0.4"}):
        assert holiday_on(date(2026, 11, 26))[2] == Decimal("0.4")  # type: ignore[index]
    with override_settings(ATLAS_HOLIDAY_CALENDAR="none"):
        assert holiday_on(date(2026, 11, 26)) is None


def test_ai_atlas_holiday_adjusts_the_target_day(tenant_a) -> None:
    as_of = date(2026, 11, 16)
    thanksgiving = date(2026, 11, 26)
    menu = make_menu(tenant_a)
    for k in range(1, 9):
        sold(tenant_a, thanksgiving - timedelta(days=7 * k), 19, covers=40, items=[(menu.soda, 1)])
    atlas.generate_forecasts(tenant_a.location, as_of)
    row = rows(tenant_a, "covers", thanksgiving, hour__isnull=True).get()
    assert row.value == Decimal("20.00")
    assert row.inputs["holiday"] == "Thanksgiving"
    assert row.inputs["holiday_factor"] == "0.50"


def test_ai_atlas_holidays_are_left_out_of_the_baseline(tenant_a) -> None:
    menu = make_menu(tenant_a)
    labor_day = date(2026, 9, 7)
    for k in range(1, 9):
        day = AS_OF + timedelta(days=7) - timedelta(days=7 * k)
        sold(tenant_a, day, 19, covers=2 if day == labor_day else 30, items=[(menu.soda, 1)])
    atlas.generate_forecasts(tenant_a.location, AS_OF)
    row = rows(tenant_a, "covers", AS_OF + timedelta(days=7), hour__isnull=True).get()
    assert "2026-09-07" not in row.inputs["days"]
    assert row.value == Decimal("30.00")


# --- INT-05 weather -------------------------------------------------------------------------------


def locate(tenant) -> None:  # type: ignore[no-untyped-def]
    tenancy.set_location_coordinates(
        location=tenant.location, latitude=Decimal("40.7128"), longitude=Decimal("-74.0060")
    )


@pytest.mark.parametrize(
    ("temp", "rain", "expected", "reasons"),
    [
        (18, 10, "10.00", 0),  # mild and dry: unadjusted
        (18, 80, "9.00", 1),  # rain × 0.90
        (2, 10, "9.20", 1),  # cold × 0.92
        (2, 80, "8.28", 2),  # both
    ],
)
def test_int05_fake_weather_adjusts_the_forecast(  # type: ignore[no-untyped-def]
    tenant_a, weather, temp, rain, expected, reasons
) -> None:
    menu = make_menu(tenant_a)
    eight_tuesdays(tenant_a, menu, recent_covers=10, others=10)
    locate(tenant_a)
    weather.set(TUESDAY, temp_max_c=temp, precipitation_probability=rain)
    atlas.generate_forecasts(tenant_a.location, AS_OF)
    row = rows(tenant_a, "covers", TUESDAY, hour__isnull=True).get()
    assert row.value == Decimal(expected)
    assert len(row.inputs["weather_reasons"]) == reasons
    assert row.inputs["weather"]["precipitation_probability"] == rain
    item = rows(tenant_a, "item", TUESDAY, subject_id=menu.burger.id, hour__isnull=True).get()
    assert item.value == (Decimal(5) * Decimal(row.inputs["factor"])).quantize(Decimal("0.01"))


def test_int05_no_coordinates_means_no_weather_call(tenant_a, weather) -> None:  # type: ignore[no-untyped-def]
    menu = make_menu(tenant_a)
    eight_tuesdays(tenant_a, menu, recent_covers=10, others=10)
    weather.set(TUESDAY, temp_max_c=0, precipitation_probability=100)
    atlas.generate_forecasts(tenant_a.location, AS_OF)
    assert weather.calls == 0
    row = rows(tenant_a, "covers", TUESDAY, hour__isnull=True).get()
    assert row.value == Decimal("10.00") and row.inputs["weather"] is None


def test_int05_labor_geofence_is_the_fallback_location(tenant_a, weather) -> None:  # type: ignore[no-untyped-def]
    menu = make_menu(tenant_a)
    eight_tuesdays(tenant_a, menu, recent_covers=10, others=10)
    staff.update_labor_settings(
        location=tenant_a.location,
        data={"geofence_lat": Decimal("40.1"), "geofence_lng": Decimal("-74.1")},
        actor=tenant_a.user("gm"),
    )
    weather.set(TUESDAY, temp_max_c=18, precipitation_probability=90)
    atlas.generate_forecasts(tenant_a.location, AS_OF)
    assert weather.calls == 1
    assert rows(tenant_a, "covers", TUESDAY, hour__isnull=True).get().value == Decimal("9.00")


def test_int05_weather_outage_never_breaks_the_forecast(tenant_a, weather, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    menu = make_menu(tenant_a)
    eight_tuesdays(tenant_a, menu, recent_covers=10, others=10)
    locate(tenant_a)

    def boom(**_):  # type: ignore[no-untyped-def]
        raise TimeoutError("open-meteo down")

    monkeypatch.setattr(weather, "daily", boom)
    atlas.generate_forecasts(tenant_a.location, AS_OF)
    assert rows(tenant_a, "covers", TUESDAY, hour__isnull=True).get().value == Decimal("10.00")


def test_int05_open_meteo_response_parsing() -> None:
    payload = {
        "daily": {
            "time": ["2026-10-06", "2026-10-07"],
            "temperature_2m_max": [12.4, None],
            "precipitation_probability_max": [70, 5],
        }
    }
    out = parse(payload)
    assert out[0].day == date(2026, 10, 6)
    assert out[0].temp_max_c == Decimal("12.4") and out[0].precipitation_probability == 70
    assert out[1].temp_max_c is None


def test_location_coordinates_must_come_in_pairs(tenant_a) -> None:
    from apps.core import errors

    with pytest.raises(errors.ValidationError):
        tenancy.set_location_coordinates(
            location=tenant_a.location, latitude=Decimal(1), longitude=None
        )
    with pytest.raises(errors.ValidationError):
        tenancy.set_location_coordinates(
            location=tenant_a.location, latitude=Decimal(91), longitude=Decimal(0)
        )


# --- API ------------------------------------------------------------------------------------------


def url(tenant, day=None):  # type: ignore[no-untyped-def]
    base = f"/api/v1/locations/{tenant.location.id}/forecast"
    return f"{base}?day={day.isoformat()}" if day else base


@freeze_time("2026-10-06 13:00:00")
def test_ai_atlas_forecast_api_covers_by_hour_and_top_items(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    menu = make_menu(tenant_a)
    eight_tuesdays(tenant_a, menu)
    atlas.generate_forecasts(tenant_a.location, AS_OF)
    response = client_for(tenant_a.user("gm")).get(url(tenant_a))  # defaults to today
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["day"] == "2026-10-06"
    assert body["covers"]["value"] == "12.22"
    assert body["covers_by_hour"] == [
        {
            "value": "12.22",
            "lower": body["covers"]["lower"],
            "upper": body["covers"]["upper"],
            "hour": 19,
        }
    ]
    assert body["top_items"][0]["name"] == "Burger"
    assert body["sales"]["value"]["currency"] == "USD"
    assert body["inputs"]["weights"][0] == 8


@freeze_time("2026-10-06 13:00:00")
def test_ai_atlas_forecast_api_chef_sees_covers_but_not_money(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    menu = make_menu(tenant_a)
    eight_tuesdays(tenant_a, menu)
    atlas.generate_forecasts(tenant_a.location, AS_OF)
    body = client_for(tenant_a.user("chef")).get(url(tenant_a, TUESDAY)).json()
    assert body["covers"]["value"] == "12.22" and body["sales"] is None


@freeze_time("2026-10-06 13:00:00")
def test_ai_atlas_forecast_api_denied_roles_and_other_tenants(
    tenant_a, tenant_b, client_for
) -> None:  # type: ignore[no-untyped-def]
    assert client_for(tenant_a.user("server")).get(url(tenant_a)).status_code == 403
    assert client_for(tenant_b.user("owner")).get(url(tenant_a)).status_code == 404
    bad = client_for(tenant_a.user("gm")).get(url(tenant_a) + "?day=tomorrow")
    assert bad.status_code == 400


@freeze_time("2026-10-06 13:00:00")
def test_ai_atlas_forecast_api_empty_day(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    body = client_for(tenant_a.user("gm")).get(url(tenant_a)).json()
    assert body["covers"] is None and body["covers_by_hour"] == [] and body["top_items"] == []
