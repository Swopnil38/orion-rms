"""Turn receipt and ticket data into ESC/POS bytes (INT-04). Pure functions: no queries."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from apps.integrations.printing.escpos import Escpos
from apps.payments.receipts import format_money


def _when(value: datetime | None, tz_name: str) -> str:
    if value is None:
        return ""
    return value.astimezone(ZoneInfo(tz_name)).strftime("%Y-%m-%d %H:%M")


def render_receipt(
    data: dict[str, Any], *, width: int, timezone: str, open_drawer: bool = False
) -> bytes:
    """A guest receipt from ``payments.receipts.receipt_data``."""
    cur = data["currency"]
    money = lambda v: format_money(v, cur)  # noqa: E731
    job = Escpos(width)
    if open_drawer:
        job.drawer_kick()
    job.align("center").bold(True).size(wide=True, tall=True).line(data["location_name"])
    job.size().bold(False)
    job.line(f"Check #{data['number']}  {data['table']}".rstrip())
    job.line(f"Server {data['server']}")
    job.line(_when(data["closed_at"] or data["opened_at"], timezone))
    job.align("left").rule()
    for line in data["lines"]:
        label = f"{line['quantity']} x {line['name']}"
        job.columns(label, "COMP" if line["comp"] else money(line["amount"]))
        for modifier in line["modifiers"]:
            job.line(f"   {modifier}")
    job.rule()
    for d in data["discounts"]:
        job.columns(d["name"], money(-d["amount"]))
    job.columns("Subtotal", money(data["subtotal"]))
    if data["service_charge_total"]:
        job.columns("Service charge", money(data["service_charge_total"]))
    job.columns("Tax (included)" if data["prices_include_tax"] else "Tax", money(data["tax_total"]))
    job.bold(True).size(tall=True).columns("Total", money(data["total"]))
    job.size().bold(False)
    if data["tip_total"]:
        job.columns("Tip", money(data["tip_total"]))
    for p in data["payments"]:
        job.columns(p["card"] or p["tender"].title(), money(p["amount"] + p["tip"]))
        if p["change"]:
            job.columns("Change", money(p["change"]))
    if data["balance_due"] > 0:
        job.bold(True).columns("Balance due", money(data["balance_due"])).bold(False)
    job.align("center").feed(1).line("Thank you!").feed(3).cut()
    return bytes(job)


def render_chit(ticket: Any, *, width: int, timezone: str) -> bytes:
    """A kitchen chit for one ticket (voided lines are left out)."""
    job = Escpos(width)
    job.align("center").bold(True).size(wide=True, tall=True).line(ticket.station.name)
    job.size(tall=True).line(f"#{ticket.check_number}  {ticket.table_label}".rstrip())
    job.size().bold(False)
    job.line(f"{ticket.mode.title()}  Server {ticket.server_name}".strip())
    job.line(_when(ticket.fired_at, timezone))
    job.align("left").rule("=")
    course = None
    for item in ticket.items.all():
        if item.status == "voided":
            continue
        if item.course != course:
            course = item.course
            job.bold(True).line(f"-- {course.upper()} --").bold(False)
        job.bold(True).size(tall=True).line(f"{item.quantity} x {item.name}")
        job.size().bold(False)
        for modifier in item.modifiers:
            job.line(f"   {modifier}")
        if item.seat:
            job.line(f"   Seat {item.seat}")
        if item.notes:
            job.line(f"   Note: {item.notes}")
        if item.allergy:
            job.bold(True).line(f"   *** ALLERGY: {item.allergy} ***").bold(False)
    job.rule("=").feed(3).cut()
    return bytes(job)


def render_test(printer_name: str, *, width: int) -> bytes:
    job = Escpos(width)
    job.align("center").bold(True).line("ORION").bold(False)
    job.line(f"Test page: {printer_name}")
    job.line("If you can read this, the printer works.")
    job.rule().feed(3).cut()
    return bytes(job)
