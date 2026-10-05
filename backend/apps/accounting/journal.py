"""Build the daily journal entry for one closed business day (FIN-06).

The entry is derived from the end-of-day report, so it can never disagree with what managers see:

    Dr  tender:<card|cash|external|house>   amounts taken, net of refunds, plus tips
    Dr  refunds                             money refunded after close (contra revenue)
    Cr  sales:<category>                    net sales by menu category
    Cr  tax, service_charge, tips           liabilities and pass-throughs
    Dr  cogs / Cr inventory                 actual food cost from the stock ledger
    +/- rounding                            whatever is left so the entry balances (flagged)

House-account charges debit ``tender:house`` (accounts receivable). Keys map to accounts in the
connected chart through ``AccountMapping``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from apps.reporting import selectors as reporting

SALES_PREFIX = "sales:"
SALES_DEFAULT = "sales:*"  # fallback account for any category without its own mapping

STATIC_KEYS: dict[str, str] = {
    "tender:cash": "Cash tender",
    "tender:card": "Card tender",
    "tender:external": "Other tender",
    "tender:house": "House accounts (receivable)",
    SALES_DEFAULT: "Sales: any category without its own account",
    "tax": "Sales tax payable",
    "service_charge": "Service charges",
    "tips": "Tips payable",
    "refunds": "Refunds after close",
    "cogs": "Cost of goods sold",
    "inventory": "Inventory",
    "rounding": "Cash over/short and rounding",
}


def is_valid_key(key: str) -> bool:
    return key in STATIC_KEYS or (
        key.startswith(SALES_PREFIX) and 1 < len(key) - len(SALES_PREFIX) <= 120
    )


@dataclass
class Line:
    key: str
    description: str
    debit: int = 0
    credit: int = 0


@dataclass
class DayJournal:
    day: date
    currency: str
    lines: list[Line] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)

    @property
    def debit_total(self) -> int:
        return sum(ln.debit for ln in self.lines)

    @property
    def credit_total(self) -> int:
        return sum(ln.credit for ln in self.lines)


def _label(key: str) -> str:
    return STATIC_KEYS.get(key) or key.removeprefix(SALES_PREFIX)


def build(location: Any, day: date) -> DayJournal:
    eod = reporting.end_of_day(location, day)
    cogs = reporting.food_cost(location, day, day).actual_cost
    debits: dict[str, int] = {}
    credits: dict[str, int] = {}

    def post(key: str, amount: int, *, debit: bool) -> None:
        """Add ``amount`` to the debit (or credit) side; a negative amount goes to the other."""
        if amount == 0:
            return
        side = debits if (amount > 0) == debit else credits
        side[key] = side.get(key, 0) + abs(amount)

    tenders: dict[str, int] = {}
    refunds = 0
    for row in eod.by_tender:
        net = int(row.amount) + int(row.tips)
        tenders[row.tender] = net
        post(f"tender:{row.tender}", net, debit=True)
        refunds += int(row.refunds)
    post("refunds", refunds, debit=True)
    for cat in eod.by_category:
        post(f"{SALES_PREFIX}{cat.label}", int(cat.net), debit=False)
    post("tax", int(eod.totals.tax), debit=False)
    post("service_charge", int(eod.totals.service_charges), debit=False)
    post("tips", int(eod.totals.tips), debit=False)
    post("cogs", int(cogs), debit=True)
    post("inventory", int(cogs), debit=False)

    gap = sum(debits.values()) - sum(credits.values())
    post("rounding", -gap if gap else 0, debit=True)  # debit side short -> debit, else credit
    lines = [Line(k, _label(k), debit=v) for k, v in debits.items()] + [
        Line(k, _label(k), credit=v) for k, v in credits.items()
    ]
    summary = {
        "net_sales": int(eod.totals.net),
        "tax": int(eod.totals.tax),
        "tips": int(eod.totals.tips),
        "service_charges": int(eod.totals.service_charges),
        "refunds": refunds,
        "cogs": int(cogs),
        "tenders": tenders,
        "rounding": -gap,  # positive: debited to balance the entry
        "open_checks": int(eod.open_checks),
        "debits": sum(ln.debit for ln in lines),
        "credits": sum(ln.credit for ln in lines),
    }
    return DayJournal(day=day, currency=location.currency, lines=lines, summary=summary)
