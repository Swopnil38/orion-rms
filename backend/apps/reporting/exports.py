"""CSV and PDF renderings of reports (FIN-03, STF-06)."""

from __future__ import annotations

import csv
from collections.abc import Iterable, Sequence
from decimal import Decimal
from io import BytesIO, StringIO
from typing import Any

from reportlab.lib.pagesizes import LETTER
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas

from .selectors import EndOfDay, FoodCost, PayrollRow, SalesRow, TipPool

EOD_SECTIONS = ("summary", "category", "item", "server", "channel", "tender", "voids", "drawers")
PAYROLL_PRESETS = ("generic", "gusto", "adp")


def dollars(cents: int | None) -> str:
    return "" if cents is None else f"{Decimal(int(cents)) / 100:.2f}"


def hours(minutes: int) -> str:
    return f"{Decimal(minutes) / 60:.2f}"


def _csv(header: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    out = StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    for row in rows:
        # Neutralize spreadsheet formulas in free text (CSV injection).
        writer.writerow(
            [f"'{v}" if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v for v in row]
        )
    return out.getvalue()


def _sales(rows: list[SalesRow], *, with_quantity: bool) -> str:
    header = ["name", "quantity" if with_quantity else "checks", "gross", "discounts", "net", "tax"]
    return _csv(
        header,
        (
            [
                r.label,
                r.quantity if with_quantity else r.checks,
                dollars(r.gross),
                dollars(r.discounts),
                dollars(r.net),
                dollars(r.tax),
            ]
            for r in rows
        ),
    )


def eod_csv(report: EndOfDay, section: str) -> str:
    t = report.totals
    if section == "summary":
        return _csv(
            ["metric", "value"],
            [
                ["business_day", report.business_day.isoformat()],
                ["gross_sales", dollars(t.gross)],
                ["discounts", dollars(t.discounts - t.comps)],
                ["comps", dollars(t.comps)],
                ["net_sales", dollars(t.net)],
                ["service_charges", dollars(t.service_charges)],
                ["tax", dollars(t.tax)],
                ["tips", dollars(t.tips)],
                ["checks", t.checks],
                ["covers", t.covers],
                ["average_check", dollars(t.average_check)],
                ["average_per_cover", dollars(t.average_cover)],
                ["voided_items", len(report.voids)],
                ["voided_checks", report.voided_checks],
                ["labor_hours", hours(report.labor_minutes)],
                ["labor_cost", dollars(report.labor_cost)],
                [
                    "labor_percent",
                    ""
                    if report.labor_percent_bp is None
                    else f"{Decimal(report.labor_percent_bp) / 100:.2f}",
                ],
                ["cash_over_short", dollars(report.over_short_total)],
            ],
        )
    if section == "category":
        return _sales(report.by_category, with_quantity=True)
    if section == "item":
        return _sales(report.by_item, with_quantity=True)
    if section in ("server", "channel"):
        rows = report.by_server if section == "server" else report.by_channel
        return _csv(
            ["name", "checks", "covers", "gross", "discounts", "net", "tax", "tips"],
            (
                [
                    r.label,
                    r.checks,
                    r.covers,
                    dollars(r.gross),
                    dollars(r.discounts),
                    dollars(r.net),
                    dollars(r.tax),
                    dollars(r.tips),
                ]
                for r in rows
            ),
        )
    if section == "tender":
        return _csv(
            ["tender", "payments", "amount", "tips", "refunds"],
            (
                [r.tender, r.count, dollars(r.amount), dollars(r.tips), dollars(r.refunds)]
                for r in report.by_tender
            ),
        )
    if section == "voids":
        return _csv(
            ["check", "item", "quantity", "amount", "reason", "was_made", "server"],
            (
                [
                    v.check_number,
                    v.name,
                    v.quantity,
                    dollars(v.amount),
                    v.reason,
                    "" if v.was_made is None else ("yes" if v.was_made else "no"),
                    v.server,
                ]
                for v in report.voids
            ),
        )
    if section == "drawers":
        return _csv(
            ["drawer", "opened_by", "counted", "expected", "over_short"],
            (
                [
                    d.drawer,
                    d.opened_by,
                    dollars(d.counted),
                    dollars(d.expected),
                    dollars(d.over_short),
                ]
                for d in report.drawers
            ),
        )
    raise ValueError(section)


def tips_csv(pool: TipPool) -> str:
    return _csv(
        ["name", "role", "hours", "points", "amount"],
        ([s.name, s.role, hours(s.minutes), s.points, dollars(s.amount)] for s in pool.shares),
    )


def _split_name(name: str) -> tuple[str, str]:
    first, _, last = name.strip().rpartition(" ")
    return (first, last) if first else (last, "")


def payroll_csv(rows: list[PayrollRow], preset: str) -> str:
    """Payroll hours export. Column layouts for Gusto/ADP follow their common hours-import
    shapes; check them against your provider's current template before importing."""
    if preset == "gusto":
        return _csv(
            [
                "first_name",
                "last_name",
                "email",
                "regular_hours",
                "overtime_hours",
                "paycheck_tips",
            ],
            (
                [
                    *_split_name(r.name),
                    r.email,
                    hours(r.regular_minutes),
                    hours(r.overtime_minutes),
                    dollars(r.tips),
                ]
                for r in rows
            ),
        )
    if preset == "adp":
        return _csv(
            ["Employee Name", "Employee ID", "Reg Hours", "O/T Hours", "Tips"],
            (
                [
                    r.name,
                    r.user_id,
                    hours(r.regular_minutes),
                    hours(r.overtime_minutes),
                    dollars(r.tips),
                ]
                for r in rows
            ),
        )
    return _csv(
        [
            "employee_id",
            "name",
            "email",
            "regular_hours",
            "overtime_hours",
            "regular_pay",
            "overtime_pay",
            "tips",
            "total",
        ],
        (
            [
                r.user_id,
                r.name,
                r.email,
                hours(r.regular_minutes),
                hours(r.overtime_minutes),
                dollars(r.regular_pay),
                dollars(r.overtime_pay),
                dollars(r.tips),
                dollars(r.total),
            ]
            for r in rows
        ),
    )


# --- EOD PDF -------------------------------------------------------------------------------------


class _Page:
    def __init__(self) -> None:
        self.buffer = BytesIO()
        self.pdf = canvas.Canvas(self.buffer, pagesize=LETTER)
        self.height = LETTER[1]
        self.y = self.height - inch

    def line(self, gap: float = 0.2) -> None:
        self.y -= gap * inch
        if self.y < inch:
            self.pdf.showPage()
            self.y = self.height - inch

    def text(self, x: float, value: str, *, bold: bool = False, size: int = 10) -> None:
        self.pdf.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        self.pdf.drawString(x * inch, self.y, value[:60])

    def heading(self, value: str) -> None:
        self.line(0.35)
        self.text(1, value, bold=True, size=12)

    def table(self, header: Sequence[str], rows: Iterable[Sequence[str]]) -> None:
        xs = [1, 3.6, 4.6, 5.6, 6.6][: len(header)]
        self.line()
        for x, h in zip(xs, header, strict=True):
            self.text(x, h, bold=True)
        for row in rows:
            self.line()
            for x, v in zip(xs, row, strict=True):
                self.text(x, str(v))

    def done(self) -> bytes:
        self.pdf.showPage()
        self.pdf.save()
        return self.buffer.getvalue()


def eod_pdf(report: EndOfDay) -> bytes:
    t, cur = report.totals, report.currency
    p = _Page()
    p.text(1, f"End of day: {report.location_name}", bold=True, size=16)
    p.line(0.3)
    p.text(1, f"Business day {report.business_day.isoformat()} ({cur})")
    p.heading("Summary")
    pct = "-" if report.labor_percent_bp is None else f"{report.labor_percent_bp / 100:.1f}%"
    p.table(
        ["", "Value"],
        [
            ["Gross sales", dollars(t.gross)],
            ["Discounts", dollars(t.discounts - t.comps)],
            ["Comps", dollars(t.comps)],
            ["Net sales", dollars(t.net)],
            ["Tax", dollars(t.tax)],
            ["Tips", dollars(t.tips)],
            ["Checks / covers", f"{t.checks} / {t.covers}"],
            ["Average check", dollars(t.average_check)],
            ["Labor hours", hours(report.labor_minutes)],
            ["Labor cost / %", f"{dollars(report.labor_cost)} / {pct}"],
            ["Cash over/short", dollars(report.over_short_total)],
        ],
    )
    p.heading("Sales by category")
    p.table(
        ["Category", "Qty", "Net"],
        ([r.label, str(r.quantity), dollars(r.net)] for r in report.by_category),
    )
    p.heading("Payments")
    p.table(
        ["Tender", "Count", "Amount", "Tips", "Refunds"],
        (
            [r.tender, str(r.count), dollars(r.amount), dollars(r.tips), dollars(r.refunds)]
            for r in report.by_tender
        ),
    )
    p.heading("Servers")
    p.table(
        ["Server", "Checks", "Net", "Tips"],
        ([r.label, str(r.checks), dollars(r.net), dollars(r.tips)] for r in report.by_server),
    )
    if report.voids:
        p.heading("Voids")
        p.table(
            ["Item", "Check", "Amount", "Reason"],
            ([v.name, str(v.check_number), dollars(v.amount), v.reason] for v in report.voids),
        )
    if report.drawers:
        p.heading("Cash drawers")
        p.table(
            ["Drawer", "Counted", "Expected", "Over/short"],
            (
                [d.drawer, dollars(d.counted), dollars(d.expected), dollars(d.over_short)]
                for d in report.drawers
            ),
        )
    return p.done()


def _pct(bp: int | None) -> Decimal | str:
    return "" if bp is None else (Decimal(bp) / 100).quantize(Decimal("0.01"))


# Numbers go out as Decimals, not text, so negative values are not mistaken for formulas.
def _amount(cents: int) -> Decimal:
    return (Decimal(int(cents)) / 100).quantize(Decimal("0.01"))


def _qty(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.0001"))


def food_cost_csv(report: FoodCost) -> str:
    """FIN-04 variance by ingredient, then a TOTAL row with the food cost % of net sales."""
    rows: list[list[Any]] = [
        [
            ln.ingredient_name,
            ln.base_unit,
            _qty(ln.theoretical_quantity),
            _qty(ln.actual_quantity),
            _qty(ln.variance_quantity),
            _amount(ln.theoretical_cost),
            _amount(ln.actual_cost),
            _amount(ln.variance_cost),
            _amount(ln.waste_cost),
            _amount(ln.count_adjustment_cost),
        ]
        for ln in report.lines
    ]
    rows.append(
        [
            "TOTAL",
            "",
            "",
            "",
            "",
            _amount(report.theoretical_cost),
            _amount(report.actual_cost),
            _amount(report.variance_cost),
            _amount(sum(ln.waste_cost for ln in report.lines)),
            _amount(sum(ln.count_adjustment_cost for ln in report.lines)),
        ]
    )
    rows.append(["NET_SALES", "", "", "", "", _amount(report.net_sales), "", "", "", ""])
    rows.append(
        [
            "FOOD_COST_PERCENT",
            "",
            "",
            "",
            "",
            _pct(report.theoretical_percent_bp),
            _pct(report.actual_percent_bp),
            _pct(report.variance_percent_bp),
            "",
            "",
        ]
    )
    return _csv(
        [
            "ingredient",
            "unit",
            "theoretical_qty",
            "actual_qty",
            "variance_qty",
            "theoretical_cost",
            "actual_cost",
            "variance_cost",
            "waste_cost",
            "count_adjustment_cost",
        ],
        rows,
    )
