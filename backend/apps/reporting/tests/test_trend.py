"""Today dashboard trend: daily series, hourly buckets and channels agree with FIN-01/FIN-02."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from freezegun import freeze_time
from rest_framework.test import APIClient

from apps.menu.tests.factories import make_menu
from apps.orders import selectors as orders_selectors
from apps.orders import services as orders
from apps.payments import services as payments
from apps.payments.tests.factories import ready_check
from apps.reporting import selectors

pytestmark = pytest.mark.django_db

DAY = date(2026, 10, 5)
NOW = "2026-10-05 20:00:00"  # 16:00 New York (EDT), business day 2026-10-05
READER = "tmr_fake_1"


@pytest.fixture
def menu(tenant_a):
    return make_menu(tenant_a)


def url(tenant) -> str:
    return f"/api/v1/locations/{tenant.location.id}/reports/trend"


def sell(tenant, menu, at: str, *items, **kwargs):
    """Open, pay by card and close a check at the frozen instant ``at`` (UTC)."""
    server = tenant.user("server")
    with freeze_time(at):
        check = ready_check(tenant, menu, *items, **kwargs)
        payments.start_card_payment(
            location=tenant.location,
            check_id=check.id,
            amount=int(check.total),
            actor=server,
            reader_id=READER,
        )
        check = orders.close_check(
            check=orders_selectors.get_check(tenant.location, check.id), actor=server
        )
    return check


def net(check) -> int:
    return int(check.total) - int(check.tax_total) - int(check.service_charge_total)


def get(tenant, client_for, role="gm", **params):
    return client_for(tenant.user(role)).get(url(tenant), params)


@freeze_time(NOW)
def test_trend_shape_default_is_fourteen_zero_filled_days(tenant_a, client_for) -> None:
    r = get(tenant_a, client_for)
    assert r.status_code == 200
    body = r.json()
    assert body["business_day"] == "2026-10-05"
    assert [d["business_day"] for d in body["days"]] == [
        str(DAY - timedelta(days=n)) for n in range(13, -1, -1)
    ]
    zero = {"amount": 0, "currency": "USD"}
    assert all(d["net_sales"] == zero and d["covers"] == 0 for d in body["days"])
    assert all(d["checks"] == 0 for d in body["days"])
    assert [h["hour"] for h in body["hourly"]] == list(range(24))
    assert all(h["net_sales"] == zero and h["checks"] == 0 for h in body["hourly"])
    assert body["sales_by_channel"] == []


def test_trend_matches_dashboard_and_eod_for_today(tenant_a, menu, client_for) -> None:
    c1 = sell(tenant_a, menu, "2026-10-05 16:10:00", covers=2)  # 12:10 local
    c2 = sell(tenant_a, menu, "2026-10-05 17:45:00", menu.soda, covers=3)  # 13:45 local
    with freeze_time(NOW):
        body = get(tenant_a, client_for).json()
        dash = selectors.dashboard(tenant_a.location)
        eod = selectors.end_of_day(tenant_a.location, DAY)
    today = body["days"][-1]
    assert today["business_day"] == "2026-10-05"
    assert today["net_sales"]["amount"] == net(c1) + net(c2) == dash.today.net_sales
    assert today["net_sales"]["amount"] == eod.totals.net
    assert (today["checks"], today["covers"]) == (2, 5)
    assert (today["checks"], today["covers"]) == (eod.totals.checks, eod.totals.covers)
    assert today["checks"] == dash.today.checks and today["covers"] == dash.today.covers
    hourly = {h["hour"]: h for h in body["hourly"]}
    assert hourly[12]["net_sales"]["amount"] == net(c1) and hourly[12]["checks"] == 1
    assert hourly[13]["net_sales"]["amount"] == net(c2) and hourly[13]["checks"] == 1
    assert sum(h["net_sales"]["amount"] for h in body["hourly"]) == eod.totals.net
    assert [
        (c["channel"], c["net_sales"]["amount"], c["checks"]) for c in body["sales_by_channel"]
    ] == [(r.key, r.net, r.checks) for r in eod.by_channel]


def test_trend_previous_days_and_zero_fill(tenant_a, menu, client_for) -> None:
    c = sell(tenant_a, menu, "2026-10-02 18:00:00")  # Friday 14:00 local
    sell(tenant_a, menu, "2026-09-20 18:00:00")  # outside a 7-day window
    with freeze_time(NOW):
        body = get(tenant_a, client_for, days=7).json()
        eod = selectors.end_of_day(tenant_a.location, date(2026, 10, 2))
    assert body["days"][0]["business_day"] == "2026-09-29"
    by_day = {d["business_day"]: d for d in body["days"]}
    assert len(by_day) == 7
    assert by_day["2026-10-02"]["net_sales"]["amount"] == net(c) == eod.totals.net
    assert by_day["2026-10-02"]["checks"] == 1
    assert all(d["checks"] == 0 for k, d in by_day.items() if k != "2026-10-02")
    # Today's hourly view only covers today.
    assert all(h["checks"] == 0 for h in body["hourly"])


def test_trend_open_checks_are_not_sales(tenant_a, menu, client_for) -> None:
    with freeze_time("2026-10-05 17:00:00"):
        ready_check(tenant_a, menu)  # stays open
    with freeze_time(NOW):
        body = get(tenant_a, client_for).json()
    assert body["days"][-1]["checks"] == 0 and body["sales_by_channel"] == []


def test_trend_hours_respect_timezone_and_business_day_cutoff(tenant_a, menu, client_for) -> None:
    # 02:30 local on Oct 6 (06:30 UTC) is still business day Oct 5 (cutoff 04:00).
    late = sell(tenant_a, menu, "2026-10-06 06:30:00")
    # 05:00 local on Oct 6 is the next business day.
    sell(tenant_a, menu, "2026-10-06 09:00:00")
    with freeze_time("2026-10-06 07:00:00"):  # 03:00 local, still Oct 5
        body = get(tenant_a, client_for, days=2).json()
    assert body["business_day"] == "2026-10-05"
    assert [d["business_day"] for d in body["days"]] == ["2026-10-04", "2026-10-05"]
    assert body["days"][-1]["checks"] == 1
    hourly = {h["hour"]: h for h in body["hourly"]}
    assert hourly[2]["net_sales"]["amount"] == net(late) and hourly[2]["checks"] == 1
    assert hourly[6]["checks"] == 0  # the UTC hour is not used
    assert sum(h["checks"] for h in body["hourly"]) == 1
    with freeze_time("2026-10-06 09:30:00"):  # 05:30 local: new business day
        today = get(tenant_a, client_for, days=2).json()
    assert today["business_day"] == "2026-10-06"
    assert today["days"][-1]["checks"] == 1  # the 05:00 check
    assert today["days"][0]["checks"] == 1  # the late check, still Oct 5
    assert {h["hour"] for h in today["hourly"] if h["checks"]} == {5}


@freeze_time(NOW)
@pytest.mark.parametrize("days", ["1", "0", "-3", "91", "abc", ""])
def test_trend_days_out_of_bounds_is_validation_error(tenant_a, client_for, days) -> None:
    r = get(tenant_a, client_for, days=days)
    assert r.status_code == 400
    assert "days" in r.json()["error"]["fields"]


@freeze_time(NOW)
def test_trend_days_bounds_are_inclusive(tenant_a, client_for) -> None:
    assert len(get(tenant_a, client_for, days=2).json()["days"]) == 2
    assert len(get(tenant_a, client_for, days=90).json()["days"]) == 90


@freeze_time(NOW)
def test_trend_needs_reports_view(tenant_a, client_for) -> None:
    assert get(tenant_a, client_for, role="server").status_code == 403
    assert get(tenant_a, client_for, role="shift_manager").status_code == 200
    assert APIClient().get(url(tenant_a)).status_code in (401, 403)


def test_trend_tenant_isolation(tenant_a, tenant_b, menu, client_for) -> None:
    sell(tenant_a, menu, "2026-10-05 16:10:00")
    other = client_for(tenant_b.user("gm"))
    with freeze_time(NOW):
        assert other.get(url(tenant_a)).status_code in (403, 404)
        mine = other.get(url(tenant_b)).json()
        assert all(d["checks"] == 0 for d in mine["days"])
        assert mine["sales_by_channel"] == []
        assert client_for(tenant_a.user("gm")).get(url(tenant_b)).status_code in (403, 404)


def test_trend_query_count_is_small_and_constant(
    tenant_a, menu, client_for, django_assert_max_num_queries
) -> None:
    for i in range(3):
        sell(tenant_a, menu, f"2026-10-0{i + 1} 16:00:00")
    client = client_for(tenant_a.user("gm"))
    with freeze_time(NOW):
        client.get(url(tenant_a), {"days": 2})  # warm caches
        with django_assert_max_num_queries(12):
            assert client.get(url(tenant_a), {"days": 90}).status_code == 200
