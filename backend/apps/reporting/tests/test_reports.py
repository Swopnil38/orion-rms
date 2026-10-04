"""FIN-01..03 and STF-06 (tips, payroll export) acceptance criteria."""

from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from io import StringIO
from zoneinfo import ZoneInfo

import pytest
from freezegun import freeze_time

from apps.menu import services as menu_services
from apps.menu.tests.factories import make_menu, option
from apps.notifications.models import OutboundMessage
from apps.orders import selectors as orders_selectors
from apps.orders import services as orders
from apps.orders.tests.factories import approval, burger_line
from apps.payments import services as payments
from apps.payments.tests.factories import open_drawer, ready_check
from apps.reporting import exports, selectors, tasks
from apps.staff import services as staff
from apps.staff.tests.factories import wage

pytestmark = pytest.mark.django_db

DAY = date(2026, 10, 5)
NOW = "2026-10-05 20:00:00"  # 16:00 New York
READER = "tmr_fake_1"


@pytest.fixture
def menu(tenant_a):
    return make_menu(tenant_a)


def _reload(tenant, check):
    return orders_selectors.get_check(tenant.location, check.id)


def _local(tenant, hour, minute=0, day=DAY):
    return datetime(
        day.year, day.month, day.day, hour, minute, tzinfo=ZoneInfo(tenant.location.timezone)
    )


def run_day(tenant, menu):
    """A small service: a card check with a voided item, a cash check with a comp and two
    covers, a voided check, an open check, and a cook's shift. Returns the closed checks."""
    server = tenant.user("server")
    loc = tenant.location
    session = open_drawer(tenant)
    # Check 1: fries + soda + burger (burger voided after send), paid by card with a tip.
    c1 = ready_check(tenant, menu)
    c1 = orders.add_items(
        check=c1,
        items=[
            {
                "item_id": menu.burger.id,
                "modifiers": [{"option_id": str(option(menu.temp, "Medium rare").id)}],
            }
        ],
        actor=server,
    )
    c1 = orders.send_items(check=c1, actor=server)
    burger = next(i for i in orders_selectors.active_items(c1) if i.item_id == menu.burger.id)
    orders.void_item(
        item=burger,
        actor=server,
        reason="Wrong table",
        was_made=True,
        approval_token=approval(tenant, "orders.void_sent_item"),
    )
    c1 = _reload(tenant, c1)
    payments.start_card_payment(
        location=loc, check_id=c1.id, amount=int(c1.total), tip=180, actor=server, reader_id=READER
    )
    c1 = orders.close_check(check=_reload(tenant, c1), actor=server)
    # Check 2: burger + fries for two, fries comped, paid cash with a cash tip.
    c2 = ready_check(tenant, menu, menu.fries, covers=2)
    c2 = orders.add_items(
        check=c2,
        items=[
            {
                "item_id": menu.burger.id,
                "modifiers": [{"option_id": str(option(menu.temp, "Medium rare").id)}],
            }
        ],
        actor=server,
    )
    c2 = orders.send_items(check=c2, actor=server)
    fries = next(i for i in orders_selectors.active_items(c2) if i.item_id == menu.fries.id)
    orders.apply_discount(
        check=c2,
        actor=server,
        item_id=fries.id,
        comp=True,
        reason="Long wait",
        approval_token=approval(tenant, "orders.comp"),
    )
    c2 = _reload(tenant, c2)
    payments.pay_cash(
        location=loc,
        check_id=c2.id,
        amount=int(c2.total),
        tendered=int(c2.total) + 500,
        tip=200,
        actor=server,
        drawer_id=session.drawer_id,
    )
    c2 = orders.close_check(check=_reload(tenant, c2), actor=server)
    # Check 3: voided.
    c3 = ready_check(tenant, menu, menu.soda)
    orders.void_check(
        check=c3,
        actor=server,
        reason="Walked out",
        approval_token=approval(tenant, "orders.void_sent_item"),
    )
    # Check 4: still open.
    ready_check(tenant, menu, menu.fries, sent=False)
    # Labor: a cook works 8 hours at $20.
    wage(tenant, "cook", 2000)
    staff.add_entry(
        location=loc,
        user_id=tenant.user("cook").pk,
        role="cook",
        clock_in=_local(tenant, 8),
        clock_out=_local(tenant, 16),
        reason="test",
        actor=tenant.user("gm"),
    )
    payments.close_drawer(
        session=session,
        counted_cash=20_000 + int(c2.total) + 200 - 100,
        actor=tenant.user("shift_manager"),
    )
    return [c1, c2]


@freeze_time(NOW)
def test_fin01_eod_totals_reconcile(tenant_a, menu) -> None:
    closed = run_day(tenant_a, menu)
    r = selectors.end_of_day(tenant_a.location, DAY)
    t = r.totals
    net = sum(int(c.total) - int(c.tax_total) - int(c.service_charge_total) for c in closed)
    assert t.net == net
    assert t.gross == t.net + t.discounts
    assert t.comps == 595 and t.discounts == 595
    assert t.tax == sum(int(c.tax_total) for c in closed)
    assert t.tips == 380
    assert (t.checks, t.covers) == (2, 3)
    assert t.average_check == net // 2 and t.average_cover == net // 3
    # Every breakdown adds back up to the total.
    for rows in (r.by_item, r.by_category, r.by_server, r.by_channel):
        assert sum(x.net for x in rows) == net
        assert sum(x.gross for x in rows) == t.gross
    assert sum(x.tips for x in r.by_server) == 380
    tenders = {x.tender: x for x in r.by_tender}
    assert tenders["card"].amount == int(closed[0].total) and tenders["card"].tips == 180
    assert tenders["cash"].amount == int(closed[1].total) and tenders["cash"].tips == 200
    assert [c.label for c in r.by_category] == ["Mains"]
    assert {i.label: i.quantity for i in r.by_item} == {"Burger": 1, "Fries": 2, "Soda": 1}


@freeze_time(NOW)
def test_fin01_voids_comps_covers_labor_and_cash(tenant_a, menu) -> None:
    closed = run_day(tenant_a, menu)
    r = selectors.end_of_day(tenant_a.location, DAY)
    (void,) = r.voids
    assert (void.name, void.reason, void.was_made) == ("Burger", "Wrong table", True)
    assert void.amount == 1650 and void.server
    assert r.voided_checks == 1 and r.open_checks == 1
    assert [(c.label, c.discounts) for c in r.comps] == [("Long wait", 595)]
    assert r.labor_minutes == 480 and r.labor_cost == 16_000
    assert r.labor_percent_bp == 16_000 * 10_000 // r.totals.net
    (drawer,) = r.drawers
    assert drawer.over_short == -100 and r.over_short_total == -100
    assert closed


def test_fin01_empty_day(tenant_a) -> None:
    r = selectors.end_of_day(tenant_a.location, DAY)
    assert r.totals.net == 0 and r.totals.average_check == 0 and r.labor_percent_bp is None


@freeze_time(NOW)
def test_fin01_tax_inclusive_net_excludes_tax(tenant_a, menu) -> None:
    from apps.tenancy.models import Location

    Location.objects.filter(pk=tenant_a.location.pk).update(prices_include_tax=True)
    tenant_a.location.refresh_from_db()
    check = ready_check(tenant_a, menu)
    payments.start_card_payment(
        location=tenant_a.location,
        check_id=check.id,
        amount=int(check.total),
        actor=tenant_a.user("server"),
        reader_id=READER,
    )
    check = orders.close_check(check=_reload(tenant_a, check), actor=tenant_a.user("server"))
    r = selectors.end_of_day(tenant_a.location, DAY)
    assert check.total == 895
    assert r.totals.net == 895 - int(check.tax_total)
    assert r.totals.gross + r.totals.tax == 895


@freeze_time(NOW)
def test_fin01_server_shift_report_cash_owed(tenant_a, menu) -> None:
    closed = run_day(tenant_a, menu)
    report = selectors.shift_report(tenant_a.location, tenant_a.user("server"), DAY)
    assert (report.checks, report.covers, report.open_checks) == (2, 3, 1)
    assert report.tips == 380 and report.card_tips == 180
    assert report.cash_collected == int(closed[1].total) + 200
    assert report.cash_owed == int(closed[1].total) + 200 - 180


def test_fin02_dashboard_compares_with_same_time_last_week(tenant_a, menu) -> None:
    server = tenant_a.user("server")
    with freeze_time("2026-09-28 18:00:00"):  # last Monday 14:00 local
        c = ready_check(tenant_a, menu)
        payments.start_card_payment(
            location=tenant_a.location,
            check_id=c.id,
            amount=int(c.total),
            actor=server,
            reader_id=READER,
        )
        orders.close_check(check=_reload(tenant_a, c), actor=server)
    with freeze_time("2026-09-28 23:00:00"):  # later that evening: after "now" last week
        c = ready_check(tenant_a, menu, menu.soda)
        payments.start_card_payment(
            location=tenant_a.location,
            check_id=c.id,
            amount=int(c.total),
            actor=server,
            reader_id=READER,
        )
        orders.close_check(check=_reload(tenant_a, c), actor=server)
    with freeze_time(NOW):
        c = orders.open_check(location=tenant_a.location, actor=server, covers=4)
        orders.add_items(check=c, items=[burger_line(menu)], actor=server)
        menu_services.set_86(
            item=menu.soda, location=tenant_a.location, is_86d=True, actor=tenant_a.user("chef")
        )
        d = selectors.dashboard(tenant_a.location)
    assert d.business_day == DAY
    assert d.last_week.checks == 1 and d.last_week.net_sales == 895
    assert d.today.open_checks == 1 and d.today.covers == 4 and d.today.net_sales == 0
    assert d.today.open_sales == 1650
    assert d.top_items[0].name == "Burger"
    assert d.eighty_sixed == ["Soda"]


# --- STF-06 tips and payroll ---------------------------------------------------------------------


def _tips_day(tenant, menu, method, points=None):
    staff.update_labor_settings(
        location=tenant.location,
        data={"tip_pool_method": method, "tip_pool_role_points": points or {}},
        actor=tenant.user("gm"),
    )
    with freeze_time(NOW):
        c = ready_check(tenant, menu)
        payments.start_card_payment(
            location=tenant.location,
            check_id=c.id,
            amount=int(c.total),
            tip=1001,
            actor=tenant.user("server"),
            reader_id=READER,
        )
        orders.close_check(check=_reload(tenant, c), actor=tenant.user("server"))
    for role, hours in (("server", 4), ("host", 2)):
        staff.add_entry(
            location=tenant.location,
            user_id=tenant.user(role).pk,
            role=role,
            clock_in=_local(tenant, 10),
            clock_out=_local(tenant, 10 + hours),
            reason="t",
            actor=tenant.user("gm"),
        )
    return selectors.tip_pool(tenant.location, DAY, DAY + timedelta(days=7))


def test_stf06_tip_pool_by_hours_adds_up(tenant_a, menu) -> None:
    pool = _tips_day(tenant_a, menu, "hours")
    shares = {s.role: s.amount for s in pool.shares}
    assert pool.pool == 1001
    assert shares == {"server": 667, "host": 334}  # 2:1, remainder to the larger share
    assert sum(shares.values()) == 1001


def test_stf06_tip_pool_by_role_points(tenant_a, menu) -> None:
    pool = _tips_day(tenant_a, menu, "points", {"server": 10, "host": 5})
    shares = {s.role: s.amount for s in pool.shares}
    assert shares == {"server": 801, "host": 200}  # weights 2400:600
    assert sum(shares.values()) == 1001


def test_stf06_no_pool_keeps_tips_with_server(tenant_a, menu) -> None:
    pool = _tips_day(tenant_a, menu, "none")
    assert [(s.user_id, s.amount) for s in pool.shares] == [(tenant_a.user("server").pk, 1001)]


def test_stf06_payroll_csv_presets(tenant_a, menu) -> None:
    wage(tenant_a, "server", 1500)
    _tips_day(tenant_a, menu, "hours")
    rows = selectors.payroll(tenant_a.location, DAY)
    generic = list(csv.reader(StringIO(exports.payroll_csv(rows, "generic"))))
    assert generic[0][:5] == ["employee_id", "name", "email", "regular_hours", "overtime_hours"]
    server = next(r for r in generic[1:] if r[0] == str(tenant_a.user("server").pk))
    assert server[3] == "4.00" and server[5] == "60.00" and server[7] == "6.67"
    gusto = list(csv.reader(StringIO(exports.payroll_csv(rows, "gusto"))))
    assert gusto[0][:2] == ["first_name", "last_name"]
    adp = list(csv.reader(StringIO(exports.payroll_csv(rows, "adp"))))
    assert adp[0] == ["Employee Name", "Employee ID", "Reg Hours", "O/T Hours", "Tips"]


def test_fin03_csv_neutralizes_formulas(tenant_a) -> None:
    out = exports._csv(["a"], [["=HYPERLINK(1)"], ["fine"]])
    assert "'=HYPERLINK(1)" in out and "\nfine" in out


@freeze_time(NOW)
def test_fin03_every_eod_section_exports_and_pdf_renders(tenant_a, menu) -> None:
    run_day(tenant_a, menu)
    r = selectors.end_of_day(tenant_a.location, DAY)
    for section in exports.EOD_SECTIONS:
        rows = list(csv.reader(StringIO(exports.eod_csv(r, section))))
        assert len(rows) >= 2, section
    assert exports.eod_pdf(r).startswith(b"%PDF")


def test_fin01_eod_email_goes_to_owners_and_gms_once(tenant_a, menu) -> None:
    with freeze_time(NOW):
        run_day(tenant_a, menu)
    with freeze_time("2026-10-06 12:00:00"):  # next day, 08:00 local
        assert tasks.send_eod_reports() == 2
        assert tasks.send_eod_reports() == 0
    sent = OutboundMessage.objects.filter(kind="eod_report")
    assert set(sent.values_list("to", flat=True)) == {
        tenant_a.user("owner").email,
        tenant_a.user("gm").email,
    }
    assert all(m.attachment_name == "eod-2026-10-05.pdf" for m in sent)
