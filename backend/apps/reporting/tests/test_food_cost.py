"""FIN-04 food cost: theoretical vs actual, variance by ingredient, CSV, permissions."""

from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
from io import StringIO

import pytest
from freezegun import freeze_time

from apps.inventory import services as inventory
from apps.inventory.models import MovementKind
from apps.inventory.tests.factories import make_kitchen, stock_up
from apps.orders import services as orders
from apps.payments import services as payments
from apps.payments.tests.factories import open_drawer, ready_check
from apps.reporting import exports, selectors

pytestmark = pytest.mark.django_db

DAY = date(2026, 10, 5)
NOW = "2026-10-05 20:00:00"


def sell_fries(tenant, k, capture) -> int:  # type: ignore[no-untyped-def]
    """Sell and close one check of fries + soda; returns its net sales."""
    open_drawer(tenant)
    with capture(execute=True):
        check = ready_check(tenant, k.menu)
    payments.pay_cash(
        location=tenant.location,
        check_id=check.id,
        amount=check.total,
        tendered=check.total,
        actor=tenant.user("cashier"),
    )
    check = orders.close_check(check=check, actor=tenant.user("server"))
    return int(check.total - check.tax_total - check.service_charge_total)


@freeze_time(NOW)
def test_fin04_theoretical_equals_actual_without_waste(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    k = make_kitchen(tenant_a)
    stock_up(tenant_a, k.potato, 5000, 1)  # 1 cent per gram
    net = sell_fries(tenant_a, k, django_capture_on_commit_callbacks)
    report = selectors.food_cost(tenant_a.location, DAY, DAY)
    # fries use 200 g / 0.8 yield = 250 g at 1 cent
    assert report.theoretical_cost == 250 and report.actual_cost == 250
    assert report.net_sales == net
    assert report.theoretical_percent_bp == report.actual_percent_bp
    assert report.variance_cost == 0
    (line,) = report.lines
    assert line.ingredient_name == "Potato" and line.theoretical_quantity == Decimal(250)


@freeze_time(NOW)
def test_fin04_waste_and_count_shrink_show_as_variance_by_ingredient(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    k = make_kitchen(tenant_a)
    stock_up(tenant_a, k.potato, 5000, 1)
    sell_fries(tenant_a, k, django_capture_on_commit_callbacks)
    inventory.log_waste(
        location=tenant_a.location,
        reason="spoiled",
        quantity=Decimal(100),
        ingredient_id=k.potato.id,
    )
    inventory.post_movement(
        location=tenant_a.location,
        ingredient=k.potato,
        kind=MovementKind.COUNT,
        quantity=Decimal(-40),
        reason="count",
    )
    report = selectors.food_cost(tenant_a.location, DAY, DAY)
    (line,) = report.lines
    assert (line.theoretical_cost, line.waste_cost, line.count_adjustment_cost) == (250, 100, 40)
    assert line.actual_cost == 390 and line.variance_cost == 140
    assert line.variance_quantity == Decimal(140)
    assert report.variance_cost == 140
    assert report.actual_percent_bp > report.theoretical_percent_bp  # type: ignore[operator]


@freeze_time(NOW)
def test_fin04_receipts_and_other_days_are_not_usage(tenant_a) -> None:
    k = make_kitchen(tenant_a)
    stock_up(tenant_a, k.potato, 5000, 1)
    report = selectors.food_cost(tenant_a.location, DAY, DAY)
    assert report.lines == [] and report.actual_cost == 0
    assert report.theoretical_percent_bp is None and report.actual_percent_bp is None  # no sales


@freeze_time(NOW)
def test_fin04_costs_use_the_unit_cost_at_the_time_and_round_once(tenant_a) -> None:
    k = make_kitchen(tenant_a)
    stock_up(tenant_a, k.potato, 1000, 1)
    inventory.log_waste(
        location=tenant_a.location, reason="spoiled", quantity=Decimal(3), ingredient_id=k.potato.id
    )
    stock_up(tenant_a, k.potato, 1000, 3)  # the later price must not reprice the waste
    inventory.log_waste(
        location=tenant_a.location, reason="spoiled", quantity=Decimal(1), ingredient_id=k.potato.id
    )
    (line,) = selectors.food_cost(tenant_a.location, DAY, DAY).lines
    assert line.waste_quantity == Decimal(4)
    assert line.waste_cost == 3 + 2  # 3 g at 1c, then 1 g at the new average (2c)


@freeze_time(NOW)
def test_fin04_api_json_csv_and_permissions(
    tenant_a, tenant_b, client_for, django_capture_on_commit_callbacks
) -> None:
    k = make_kitchen(tenant_a)
    stock_up(tenant_a, k.potato, 5000, 1)
    sell_fries(tenant_a, k, django_capture_on_commit_callbacks)
    url = f"/api/v1/locations/{tenant_a.location.id}/reports/food-cost"
    chef = client_for(tenant_a.user("chef"))
    body = chef.get(url, {"start": "2026-10-05", "end": "2026-10-05"}).json()
    assert body["theoretical_cost"]["amount"] == 250
    assert body["lines"][0]["ingredient_name"] == "Potato"
    r = chef.get(url, {"start": "2026-10-05", "end": "2026-10-05", "export": "csv"})
    assert r.status_code == 200 and r["Content-Type"].startswith("text/csv")
    rows = list(csv.reader(StringIO(r.content.decode())))
    assert any("Potato" in row for row in rows)
    assert exports.food_cost_csv(selectors.food_cost(tenant_a.location, DAY, DAY))
    assert chef.get(url, {"start": "2026-10-06", "end": "2026-10-05"}).status_code == 400
    assert chef.get(url, {"start": "2025-01-01", "end": "2026-10-05"}).status_code == 400
    for role in ("server", "cook", "cashier"):
        assert client_for(tenant_a.user(role)).get(url).status_code == 403, role
    assert client_for(tenant_b.user("gm")).get(url).status_code == 404
