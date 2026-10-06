"""CSV rendering of the ledger reports (FIN-03 applies to every report).

Amounts are written as decimal numbers (major units), text cells that could be read as a
spreadsheet formula are prefixed with an apostrophe."""

from __future__ import annotations

import csv
from decimal import Decimal
from io import StringIO

from .ledger_selectors import BalanceSheet, GeneralLedger, ProfitLoss, TrialBalance


def _amount(cents: int) -> Decimal:
    return (Decimal(int(cents)) / 100).quantize(Decimal("0.01"))


def _text(value: str) -> str:
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def _render(header: list[str], rows: list[list[object]]) -> str:
    out = StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue()


def trial_balance_csv(report: TrialBalance) -> str:
    rows: list[list[object]] = [
        [r.code, _text(r.name), r.type, _amount(r.debit), _amount(r.credit)] for r in report.rows
    ]
    rows.append(["", "Total", "", _amount(report.total_debit), _amount(report.total_credit)])
    return _render(["code", "account", "type", "debit", "credit"], rows)


def profit_loss_csv(report: ProfitLoss) -> str:
    rows: list[list[object]] = []
    for section, items, total_label, total in (
        ("revenue", report.revenue, "total_revenue", report.total_revenue),
        ("cogs", report.cogs, "total_cogs", report.total_cogs),
    ):
        rows += [[section, r.code, _text(r.name), _amount(r.amount)] for r in items]
        rows.append([total_label, "", "", _amount(total)])
    rows.append(["gross_profit", "", "", _amount(report.gross_profit)])
    rows += [["expense", r.code, _text(r.name), _amount(r.amount)] for r in report.expenses]
    rows.append(["total_expenses", "", "", _amount(report.total_expenses)])
    rows.append(["net_income", "", "", _amount(report.net_income)])
    return _render(["section", "code", "account", "amount"], rows)


def balance_sheet_csv(report: BalanceSheet) -> str:
    rows: list[list[object]] = []
    for section, items, total_label, total in (
        ("asset", report.assets, "total_assets", report.total_assets),
        ("liability", report.liabilities, "total_liabilities", report.total_liabilities),
    ):
        rows += [[section, r.code, _text(r.name), _amount(r.amount)] for r in items]
        rows.append([total_label, "", "", _amount(total)])
    rows += [["equity", r.code, _text(r.name), _amount(r.amount)] for r in report.equity]
    rows.append(["equity", "", "Current earnings", _amount(report.current_earnings)])
    rows.append(["total_equity", "", "", _amount(report.total_equity)])
    rows.append(
        ["total_liabilities_and_equity", "", "", _amount(report.total_liabilities_and_equity)]
    )
    return _render(["section", "code", "account", "amount"], rows)


def general_ledger_csv(report: GeneralLedger) -> str:
    rows: list[list[object]] = [
        ["", "", "Opening balance", "", "", "", _amount(report.opening_balance)]
    ]
    rows += [
        [
            r.entry_date.isoformat(),
            _text(r.reference),
            _text(r.memo),
            _text(r.line_memo),
            _amount(r.debit),
            _amount(r.credit),
            _amount(r.balance),
        ]
        for r in report.rows
    ]
    return _render(["date", "reference", "memo", "line_memo", "debit", "credit", "balance"], rows)
