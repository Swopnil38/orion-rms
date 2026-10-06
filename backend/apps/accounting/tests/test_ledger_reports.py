"""FIN-06 in-house ledger: trial balance, profit and loss, balance sheet, general ledger."""

from __future__ import annotations

from datetime import date

import pytest
from freezegun import freeze_time

from apps.accounting import ledger_exports as exports
from apps.accounting import ledger_selectors as sel
from apps.accounting import ledger_services as ledger
from apps.core import errors
from apps.reporting import selectors as reporting
from apps.tenancy import services as tenancy

from .factories import DAY, LATER, NOW, chart, manual, sell_day

pytestmark = pytest.mark.django_db
D = date.fromisoformat(DAY)
D1, D2, D3 = date(2026, 10, 1), date(2026, 10, 2), date(2026, 10, 3)


@pytest.fixture
def books(tenant_a):  # type: ignore[no-untyped-def]
    """Capital in, a purchase, rent, then a closed sales day posted by the ledger."""
    with freeze_time(LATER):
        manual(tenant_a, "1000", "3000", 50_000_00, day=D1, reference="capital")
        manual(tenant_a, "1300", "1000", 4_000_00, day=D2, reference="stock")
        manual(tenant_a, "6100", "1000", 2_000_00, day=D2, reference="rent")
        manual(tenant_a, "5000", "1300", 900_00, day=D3, reference="cogs")
    return tenant_a


@pytest.fixture
def sold(books, menu):  # type: ignore[no-untyped-def]
    with freeze_time(NOW):
        closed = sell_day(books, menu)
    with freeze_time(LATER):
        entry = ledger.post_day(location=books.location, day=D)
        eod = reporting.end_of_day(books.location, D)
    return books, closed, entry, eod


def test_fin06_empty_ledger_reports_are_zero_and_balanced(tenant_a) -> None:
    loc = [tenant_a.location]
    tb = sel.trial_balance(loc, D)
    assert tb.rows == [] and tb.total_debit == tb.total_credit == 0 and tb.balanced
    pl = sel.profit_loss(loc, D1, D)
    assert pl.net_income == pl.total_revenue == pl.total_expenses == pl.gross_profit == 0
    bs = sel.balance_sheet(loc, D)
    assert bs.balanced and bs.total_assets == bs.total_equity == 0


def test_fin06_trial_balance_balances_and_respects_the_as_of_date(books) -> None:
    loc = [books.location]
    tb = sel.trial_balance(loc, D3)
    assert tb.balanced and tb.total_debit == tb.total_credit
    rows = {r.code: r for r in tb.rows}
    assert rows["1000"].debit == 50_000_00 - 4_000_00 - 2_000_00
    assert rows["3000"].credit == 50_000_00 and rows["1300"].debit == 4_000_00 - 900_00
    early = sel.trial_balance(loc, D1)  # only the capital so far
    assert {r.code for r in early.rows} == {"1000", "3000"}
    assert sel.trial_balance(loc, date(2026, 9, 30)).rows == []


def test_fin06_profit_loss_sections_and_identities(sold) -> None:
    tenant, _closed, _entry, eod = sold
    pl = sel.profit_loss([tenant.location], D1, D)
    revenue = int(eod.totals.net) + int(eod.totals.service_charges)
    refunds = sum(int(r.refunds) for r in eod.by_tender)
    assert pl.total_revenue == revenue - refunds
    assert pl.total_cogs == 900_00 and pl.gross_profit == pl.total_revenue - 900_00
    assert [r.code for r in pl.expenses] == ["6100"] and pl.total_expenses == 2_000_00
    assert pl.net_income == pl.gross_profit - pl.total_expenses
    assert pl.total_revenue == sum(r.amount for r in pl.revenue)
    # The period filter matters: the sales day alone has no rent or COGS.
    day_only = sel.profit_loss([tenant.location], D, D)
    assert day_only.total_cogs == 0 and day_only.total_expenses == 0
    assert day_only.net_income == day_only.total_revenue == pl.total_revenue
    assert sel.profit_loss([tenant.location], D1, D3).total_revenue == 0


def test_fin06_profit_loss_rejects_an_end_before_the_start(tenant_a) -> None:
    with pytest.raises(errors.ValidationError):
        sel.profit_loss([tenant_a.location], D, D1)


def test_fin06_balance_sheet_balances_with_earnings_rolled_into_equity(sold) -> None:
    tenant, _closed, _entry, _eod = sold
    loc = [tenant.location]
    bs = sel.balance_sheet(loc, D)
    pl = sel.profit_loss(loc, date(2026, 1, 1), D)
    assert bs.total_assets == bs.total_liabilities_and_equity and bs.balanced
    assert bs.current_earnings == pl.net_income
    assert bs.total_equity == 50_000_00 + pl.net_income
    codes = {r.code for r in bs.liabilities}
    assert {"2100", "2200"} <= codes  # tax and tips payable
    # Every as-of date balances, including mid-history.
    for day in (D1, D2, D3, D):
        assert sel.balance_sheet(loc, day).balanced


def test_fin06_asset_equals_liability_plus_equity_after_a_reversal(sold) -> None:
    tenant, _closed, _entry, _eod = sold
    with freeze_time(LATER):
        rent = sel.entries(tenant.location, source="manual").get(reference="rent")
        ledger.reverse_entry(entry=rent, actor=tenant.user("owner"), memo="Paid by landlord")
    bs = sel.balance_sheet([tenant.location], D)
    assert bs.balanced
    assert sel.profit_loss([tenant.location], D1, D).total_expenses == 0


def test_fin06_daily_sales_entry_totals_equal_the_end_of_day_report(sold) -> None:
    tenant, _closed, entry, eod = sold
    tb = {r.code: r for r in sel.trial_balance([tenant.location], D).rows}
    assert tb["2100"].credit == int(eod.totals.tax)
    assert tb["2200"].credit == int(eod.totals.tips)
    tenders = sum(int(r.amount) + int(r.tips) for r in eod.by_tender)
    day_lines = list(sel.entry_lines(entry))
    debits = sum(int(x.debit) for x in day_lines)
    assert debits == sum(int(x.credit) for x in day_lines) == entry.total
    cash_card = sum(
        int(x.debit) for x in day_lines if x.account.code in ("1000", "1010", "1020", "1200")
    )
    assert cash_card == tenders
    sales = sum(int(x.credit) for x in day_lines if x.account.code.startswith("40"))
    assert sales == int(eod.totals.net) + int(eod.totals.service_charges)


def test_fin06_general_ledger_running_balance_and_opening(books) -> None:
    cash = chart(books)["1000"]
    gl = sel.general_ledger([books.location], cash, D2, D3)
    assert gl.opening_balance == 50_000_00  # the capital, before the window
    assert [(r.debit, r.credit) for r in gl.rows] == [(0, 4_000_00), (0, 2_000_00)]
    assert [r.balance for r in gl.rows] == [46_000_00, 44_000_00]
    assert gl.closing_balance == 44_000_00 and gl.count == 2
    assert gl.total_credit == 6_000_00 and gl.total_debit == 0


def test_fin06_general_ledger_credit_normal_account_runs_on_the_credit_side(books) -> None:
    equity = chart(books)["3000"]
    gl = sel.general_ledger([books.location], equity, D1, D3)
    assert [r.balance for r in gl.rows] == [50_000_00] and gl.closing_balance == 50_000_00


def test_fin06_general_ledger_pages_keep_the_running_balance(tenant_a) -> None:
    with freeze_time(LATER):
        for i in range(7):
            manual(tenant_a, "1000", "3000", 100 * (i + 1), reference=f"r{i}", day=D1)
    cash = chart(tenant_a)["1000"]
    full = sel.general_ledger([tenant_a.location], cash, D1, D, page_size=100)
    paged = []
    for page in (1, 2, 3):
        got = sel.general_ledger([tenant_a.location], cash, D1, D, page=page, page_size=3)
        assert got.count == 7 and got.closing_balance == full.closing_balance == 2_800
        paged += got.rows
    assert [r.balance for r in paged] == [r.balance for r in full.rows]
    assert [r.balance for r in paged][-1] == 2_800
    assert [r.reference for r in paged] == [f"r{i}" for i in range(7)]


def test_fin06_reports_are_scoped_to_the_location_and_roll_up_on_request(tenant_a) -> None:
    other = tenancy.create_location(brand=tenant_a.location.brand, name="Second", slug="second")
    with freeze_time(LATER):
        manual(tenant_a, "1000", "3000", 1_000, reference="a")
        manual(tenant_a, "1000", "3000", 250, reference="b", location=other)
    here = sel.trial_balance([tenant_a.location], D)
    there = sel.trial_balance([other], D)
    both = sel.trial_balance([tenant_a.location, other], D)
    assert here.total_debit == 1_000 and there.total_debit == 250 and both.total_debit == 1_250
    cash = chart(tenant_a)["1000"]
    assert sel.general_ledger([other], cash, D1, D).total_debit == 250


def test_fin06_reports_refuse_locations_of_two_organizations_or_foreign_accounts(
    tenant_a, tenant_b
) -> None:
    with pytest.raises(errors.PermissionDenied):
        sel.trial_balance([tenant_a.location, tenant_b.location], D)
    foreign = chart(tenant_b)["1000"]
    with pytest.raises(errors.NotFound):
        sel.general_ledger([tenant_a.location], foreign, D1, D)
    with pytest.raises(errors.ValidationError):
        sel.trial_balance([], D)


def test_fin06_csv_exports_use_decimal_amounts_and_neutralize_formulas(books) -> None:
    acct = ledger.create_account(
        organization=books.org, code="6800", name="=SUM(A1)", type="expense", actor=None
    )
    with freeze_time(LATER):
        ledger.post_manual_entry(
            location=books.location,
            entry_date=D3,
            lines=[
                {"account_id": str(acct.id), "debit": 1_234},
                {"account_id": str(chart(books)["1000"].id), "credit": 1_234},
            ],
            memo="+cmd",
            actor=books.user("owner"),
        )
    loc = [books.location]
    tb = exports.trial_balance_csv(sel.trial_balance(loc, D3))
    assert (
        "'=SUM(A1)" in tb
        and "12.34" in tb
        and tb.splitlines()[0] == "code,account,type,debit,credit"
    )
    assert "net_income" in exports.profit_loss_csv(sel.profit_loss(loc, D1, D3))
    assert "total_assets" in exports.balance_sheet_csv(sel.balance_sheet(loc, D3))
    gl = exports.general_ledger_csv(sel.general_ledger(loc, acct, D1, D3))
    assert "12.34" in gl and "'+cmd" in gl
