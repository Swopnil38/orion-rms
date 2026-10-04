"""FIN-05 P&L lite, and the multi-location overview (R2)."""

from __future__ import annotations

from datetime import date

import pytest
from freezegun import freeze_time

from apps.accounts import services as accounts
from apps.audit.models import AuditEntry
from apps.core import errors
from apps.finance import selectors, services
from apps.inventory.tests.factories import make_kitchen, stock_up
from apps.menu.tests.factories import make_menu
from apps.orders import services as orders
from apps.payments import services as payments
from apps.payments.tests.factories import open_drawer, ready_check
from apps.tenancy import services as tenancy

pytestmark = pytest.mark.django_db

NOW = "2026-10-05 20:00:00"
DAY = date(2026, 10, 5)


def expense(tenant, category="rent", amount=3_100_00, month="2026-10"):
    return services.save_expense(
        location=tenant.location,
        data={"category": category, "amount": amount, "month": month, "note": "x"},
        actor=tenant.user("gm"),
    )


def sell(tenant, capture, menu=None) -> int:
    open_drawer(tenant)
    menu = menu or make_menu(tenant)
    with capture(execute=True):
        check = ready_check(tenant, menu)
    payments.pay_cash(
        location=tenant.location,
        check_id=check.id,
        amount=check.total,
        tendered=check.total,
        actor=tenant.user("cashier"),
    )
    check = orders.close_check(check=check, actor=tenant.user("server"))
    return int(check.total - check.tax_total - check.service_charge_total)


# --- Expenses ------------------------------------------------------------------------------------


def test_fin05_prorate_adds_up_and_rounds_once() -> None:
    p = selectors.prorate
    assert p(1000, date(2026, 6, 1), date(2026, 6, 30), date(2026, 6, 1), date(2026, 6, 10)) == 333
    parts = [
        p(1000, date(2026, 6, 1), date(2026, 6, 30), date(2026, 6, 1), date(2026, 6, 10)),
        p(1000, date(2026, 6, 1), date(2026, 6, 30), date(2026, 6, 11), date(2026, 6, 20)),
        p(1000, date(2026, 6, 1), date(2026, 6, 30), date(2026, 6, 21), date(2026, 6, 30)),
    ]
    assert sum(parts) == 1000
    assert p(1000, date(2026, 6, 1), date(2026, 6, 30), date(2026, 7, 1), date(2026, 7, 5)) == 0
    assert p(1, date(2026, 6, 1), date(2026, 6, 30), date(2026, 5, 1), date(2026, 7, 5)) == 1


def test_fin05_expense_create_edit_void_is_audited(tenant_a) -> None:
    e = expense(tenant_a)
    assert (e.period_start, e.period_end) == (date(2026, 10, 1), date(2026, 10, 31))
    e = services.save_expense(
        location=tenant_a.location, expense=e, data={"amount": 100}, actor=tenant_a.user("gm")
    )
    assert e.amount == 100
    services.void_expense(expense=e, actor=tenant_a.user("gm"))
    services.void_expense(expense=e, actor=tenant_a.user("gm"))  # replay is harmless
    actions = list(AuditEntry.objects.order_by("created_at").values_list("action", flat=True))
    assert [a for a in actions if a.startswith("finance.")] == [
        "finance.expense_created",
        "finance.expense_updated",
        "finance.expense_voided",
    ]
    assert list(selectors.expenses(tenant_a.location)) == []
    with pytest.raises(errors.InvalidTransition):
        services.save_expense(
            location=tenant_a.location, expense=e, data={"amount": 5}, actor=tenant_a.user("gm")
        )


@pytest.mark.parametrize(
    "data",
    [
        {"category": "rent", "amount": 0, "month": "2026-10"},
        {"category": "nope", "amount": 5, "month": "2026-10"},
        {"category": "rent", "amount": 5, "month": "2026-13"},
        {"category": "rent", "amount": 5},
        {"category": "rent", "amount": 5, "period_start": DAY, "period_end": date(2026, 10, 1)},
    ],
)
def test_fin05_expense_validation(tenant_a, data) -> None:
    with pytest.raises(errors.ValidationError):
        services.save_expense(location=tenant_a.location, data=data, actor=tenant_a.user("gm"))


# --- P&L -----------------------------------------------------------------------------------------


@freeze_time(NOW)
def test_fin05_pnl_revenue_cogs_labor_expenses_prime_cost(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    k = make_kitchen(tenant_a)
    stock_up(tenant_a, k.potato, 5000, 1)
    net = sell(tenant_a, django_capture_on_commit_callbacks, k.menu)
    expense(tenant_a, "rent", 3_100)  # 100 a day in October
    expense(tenant_a, "utilities", 31)
    p = selectors.pnl(tenant_a.location, DAY, DAY)
    assert p.revenue == net and p.cogs == 250 and p.labor == 0
    assert p.operating_expenses == 101 and p.prime_cost == 250
    assert [e.category for e in p.expenses] == ["rent", "utilities"]
    assert p.net_operating_income == net - 250 - 101
    assert p.prime_cost_percent_bp == round(250 * 10_000 / net)
    assert p.gross_profit == net - 250


@freeze_time(NOW)
def test_fin05_pnl_with_no_sales_has_no_percentages(tenant_a) -> None:
    expense(tenant_a, "rent", 3_100)
    p = selectors.pnl(tenant_a.location, DAY, DAY)
    assert p.revenue == 0 and p.net_operating_income == -100
    assert p.prime_cost_percent_bp is None and p.net_operating_income_percent_bp is None


@freeze_time(NOW)
def test_fin05_api_permissions_crud_and_csv(tenant_a, tenant_b, client_for) -> None:
    gm = client_for(tenant_a.user("gm"))
    base = f"/api/v1/locations/{tenant_a.location.id}"
    created = gm.post(
        f"{base}/expenses",
        {
            "category": "marketing",
            "amount": {"amount": 5000, "currency": "USD"},
            "month": "2026-10",
        },
        format="json",
    )
    assert created.status_code == 201, created.content
    eid = created.json()["id"]
    assert gm.get(f"{base}/expenses").json()[0]["id"] == eid
    r = gm.patch(f"{base}/expenses/{eid}", {"note": "flyers"}, format="json")
    assert r.status_code == 200 and r.json()["note"] == "flyers"
    pnl = gm.get(f"{base}/reports/pnl", {"start": "2026-10-01", "end": "2026-10-31"}).json()
    assert pnl["operating_expenses"]["amount"] == 5000
    csv = gm.get(f"{base}/reports/pnl", {"export": "csv"})
    assert csv.status_code == 200 and csv["Content-Type"].startswith("text/csv")
    assert gm.get(f"{base}/reports/pnl", {"start": "bad"}).status_code == 400
    assert gm.delete(f"{base}/expenses/{eid}").status_code == 204
    assert gm.get(f"{base}/expenses").json() == []
    sm = client_for(tenant_a.user("shift_manager"))
    for call in (
        sm.get(f"{base}/expenses"),
        sm.get(f"{base}/reports/pnl"),
        sm.post(f"{base}/expenses", {}, format="json"),
    ):
        assert call.status_code == 403
    other = client_for(tenant_b.user("gm"))
    assert other.get(f"{base}/reports/pnl").status_code == 404
    assert other.delete(f"{base}/expenses/{eid}").status_code == 404


@freeze_time(NOW)
def test_fin05_other_org_expense_is_404(tenant_a, tenant_b, client_for) -> None:
    foreign = expense(tenant_b)
    gm = client_for(tenant_a.user("gm"))
    url = f"/api/v1/locations/{tenant_a.location.id}/expenses/{foreign.id}"
    assert gm.patch(url, {"note": "x"}, format="json").status_code == 404


# --- Multi-location ------------------------------------------------------------------------------


def second_location(tenant):
    brand = tenant.location.brand
    return tenancy.create_location(brand=brand, name="Alpha Eats Second")


@freeze_time(NOW)
def test_r2_org_pnl_rolls_up_visible_locations(tenant_a, client_for) -> None:
    second = second_location(tenant_a)
    expense(tenant_a, "rent", 3_100)
    services.save_expense(
        location=second,
        data={"category": "rent", "amount": 6_200, "month": "2026-10"},
        actor=tenant_a.user("owner"),
    )
    owner = client_for(tenant_a.user("owner"))
    body = owner.get("/api/v1/org/pnl", {"start": "2026-10-05", "end": "2026-10-05"}).json()
    assert len(body["locations"]) == 2
    assert body["total"]["operating_expenses"]["amount"] == 300
    narrowed = owner.get("/api/v1/org/pnl", {"locations": str(second.id)}).json()
    assert [r["location_id"] for r in narrowed["locations"]] == [str(second.id)]
    # A GM bound to one location sees only that one; others are denied.
    gm = client_for(tenant_a.user("gm"))
    assert len(gm.get("/api/v1/org/pnl").json()["locations"]) == 1
    assert gm.get("/api/v1/org/pnl", {"locations": str(second.id)}).status_code == 404
    assert client_for(tenant_a.user("server")).get("/api/v1/org/pnl").status_code == 403


@freeze_time(NOW)
def test_r2_overview_lists_only_locations_with_reports_view(
    tenant_a, tenant_b, client_for, django_capture_on_commit_callbacks
) -> None:
    second = second_location(tenant_a)
    sold = sell(tenant_a, django_capture_on_commit_callbacks)
    owner = client_for(tenant_a.user("owner"))
    rows = owner.get("/api/v1/org/overview").json()
    assert {r["location_name"] for r in rows} == {"Alpha Eats Main", "Alpha Eats Second"}
    main = next(r for r in rows if r["location_name"] == "Alpha Eats Main")
    assert main["net_sales"] == {"amount": sold, "currency": "USD"}
    assert main["checks"] == 1 and main["open_alerts"] == 0
    assert next(r for r in rows if r["location_id"] == str(second.id))["net_sales"]["amount"] == 0
    # GM is scoped to one location; a server has reports.view nowhere; tenants don't mix.
    assert [
        r["location_name"]
        for r in client_for(tenant_a.user("gm")).get("/api/v1/org/overview").json()
    ] == ["Alpha Eats Main"]
    assert client_for(tenant_a.user("server")).get("/api/v1/org/overview").json() == []
    assert (
        client_for(tenant_b.user("owner"))
        .get("/api/v1/org/overview")
        .json()[0]["net_sales"]["amount"]
        == 0
    )


@freeze_time(NOW)
def test_r2_overview_grant_at_second_location_only(tenant_a, client_for) -> None:
    second = second_location(tenant_a)
    accounts.grant_role(
        user=tenant_a.user("cashier"), organization=tenant_a.org, role="gm", location=second
    )
    rows = client_for(tenant_a.user("cashier")).get("/api/v1/org/overview").json()
    assert [r["location_id"] for r in rows] == [str(second.id)]
