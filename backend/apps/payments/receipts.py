"""Receipt content (POS-07). Printing happens in the browser via the printer's HTTP API
(Architecture §8); the server provides the same structured data and the email text."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from apps.orders import selectors as orders

from . import selectors


def _fmt(amount: int, currency: str) -> str:
    sign = "-" if amount < 0 else ""
    symbol = {"USD": "$", "NPR": "Rs "}.get(currency, f"{currency} ")
    return f"{sign}{symbol}{abs(amount) // 100}.{abs(amount) % 100:02d}"


def format_money(amount: int, currency: str) -> str:
    return _fmt(amount, currency)


def receipt_data(location: Any, check_id: UUID | str) -> dict[str, Any]:
    check = orders.get_check_detail(location, check_id)
    lines = [
        {
            "name": i.name,
            "quantity": i.quantity,
            "modifiers": [m["name"] for m in i.modifiers],
            "amount": int(i.line_subtotal),
            "comp": i.is_comp,
        }
        for i in check.items.all()
        if i.status in ("unsent", "held", "sent")
    ]
    pays = [
        {
            "tender": p.tender,
            "amount": int(p.amount),
            "tip": int(p.tip),
            "card": f"{p.card_brand.upper()} •••• {p.card_last4}" if p.card_last4 else "",
            "change": int(p.change_given or 0),
            "refunded": int(p.refunded_amount) + int(p.refunded_tip),
        }
        for p in selectors.paid_payments(location, check.id)
    ]
    return {
        "check_id": str(check.id),
        "version": check.version,
        "number": check.number,
        "location_name": location.name,
        "table": check.table_label,
        "server": check.server.full_name.split(" ")[0],
        "opened_at": check.opened_at,
        "closed_at": check.closed_at,
        "currency": location.currency,
        "lines": lines,
        "discounts": [{"name": d.name, "amount": int(d.amount)} for d in check.discounts.all()],
        "subtotal": int(check.subtotal),
        "discount_total": int(check.discount_total),
        "service_charge_total": int(check.service_charge_total),
        "tax_total": int(check.tax_total),
        "prices_include_tax": check.prices_include_tax,
        "total": int(check.total),
        "tip_total": int(check.tip_total),
        "paid_total": int(check.paid_total),
        "balance_due": check.balance_due,
        "payments": pays,
    }


def receipt_text(data: dict[str, Any]) -> str:
    cur = data["currency"]
    rows = [data["location_name"], f"Check #{data['number']}  {data['table']}".rstrip(), ""]
    for line in data["lines"]:
        label = f"{line['quantity']} x {line['name']}"
        rows.append(f"{label:<30}{_fmt(line['amount'], cur):>10}")
        rows.extend(f"   {m}" for m in line["modifiers"])
    rows.append("")
    for d in data["discounts"]:
        rows.append(f"{d['name']:<30}{_fmt(-d['amount'], cur):>10}")
    totals = [("Subtotal", data["subtotal"])]
    if data["service_charge_total"]:
        totals.append(("Service charge", data["service_charge_total"]))
    totals.append(("Tax (included)" if data["prices_include_tax"] else "Tax", data["tax_total"]))
    totals.append(("Total", data["total"]))
    if data["tip_total"]:
        totals.append(("Tip", data["tip_total"]))
    rows.extend(f"{k:<30}{_fmt(v, cur):>10}" for k, v in totals)
    for p in data["payments"]:
        label = p["card"] or p["tender"].title()
        rows.append(f"{label:<30}{_fmt(p['amount'] + p['tip'], cur):>10}")
        if p["change"]:
            rows.append(f"{'Change':<30}{_fmt(p['change'], cur):>10}")
    rows += ["", "Thank you!"]
    return "\n".join(rows)
