"""CSV rendering of the P&L (FIN-03 applies to every report)."""

from __future__ import annotations

import csv
from decimal import Decimal
from io import StringIO

from .selectors import PnL


def _amount(cents: int) -> Decimal:
    return (Decimal(int(cents)) / 100).quantize(Decimal("0.01"))


def _pct(bp: int | None) -> Decimal | str:
    return "" if bp is None else (Decimal(bp) / 100).quantize(Decimal("0.01"))


def pnl_csv(report: PnL) -> str:
    """One line per P&L row: amount and percent of revenue (numbers, not text)."""
    rows: list[tuple[str, Decimal, Decimal | str]] = [
        ("revenue", _amount(report.revenue), _pct(10_000 if report.revenue > 0 else None)),
        ("cogs", _amount(report.cogs), _pct(report.cogs_percent_bp)),
        ("gross_profit", _amount(report.gross_profit), ""),
        ("labor", _amount(report.labor), _pct(report.labor_percent_bp)),
        ("prime_cost", _amount(report.prime_cost), _pct(report.prime_cost_percent_bp)),
    ]
    rows += [(f"expense:{e.category}", _amount(e.amount), "") for e in report.expenses]
    rows += [
        (
            "operating_expenses",
            _amount(report.operating_expenses),
            _pct(report.operating_expenses_percent_bp),
        ),
        (
            "net_operating_income",
            _amount(report.net_operating_income),
            _pct(report.net_operating_income_percent_bp),
        ),
    ]
    out = StringIO()
    writer = csv.writer(out)
    writer.writerow(["line", "amount", "percent_of_revenue"])
    writer.writerows(rows)
    return out.getvalue()
