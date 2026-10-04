"""Check math (POS-05, POS-06). Pure functions on integer cents; no database access.

Rules:
- Line gross = (unit price + modifiers) × quantity.
- Item discounts first (percent rounds half-up per line; amounts are capped at the line), then
  check discounts (percent per line; amounts spread across lines in proportion to what is left,
  by largest remainder so the parts add up exactly).
- Service charge (auto-gratuity) is a percentage of the discounted subtotal, spread across lines
  the same way (it is taxed only when the location says so).
- Tax is computed per line and rounded half-up per line. With tax-inclusive prices the tax is the
  part of the line already inside the price.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from apps.core.money import percent_of, round_half_up

BP = 10_000


@dataclass
class LineIn:
    key: str
    gross: int
    tax_rate_bp: int


@dataclass
class DiscountIn:
    kind: str  # "percent" | "amount"
    value: int  # bp or cents
    line_key: str | None = None  # None = whole check
    comp: bool = False


@dataclass
class LineOut:
    key: str
    gross: int
    discount: int = 0
    service_charge: int = 0
    tax: int = 0
    total: int = 0

    @property
    def net(self) -> int:
        return self.gross - self.discount


@dataclass
class CheckTotals:
    lines: dict[str, LineOut]
    discount_amounts: list[int]
    subtotal: int
    discount_total: int
    service_charge_total: int
    tax_total: int
    total: int
    extra: dict[str, int] = field(default_factory=dict)


def allocate(amount: int, weights: list[int]) -> list[int]:
    """Split ``amount`` by ``weights`` so the parts sum exactly (largest remainder)."""
    total = sum(weights)
    if amount == 0 or total <= 0:
        return [0] * len(weights)
    raw = [Decimal(amount) * Decimal(w) / Decimal(total) for w in weights]
    parts = [int(r) for r in raw]  # truncate toward zero
    left = amount - sum(parts)
    order = sorted(range(len(weights)), key=lambda i: (raw[i] - parts[i], weights[i]), reverse=True)
    step = 1 if left > 0 else -1
    for i in order[: abs(left)]:
        parts[i] += step
    return parts


def price(
    lines: list[LineIn],
    discounts: list[DiscountIn],
    *,
    prices_include_tax: bool = False,
    service_charge_bp: int = 0,
    service_charge_taxable: bool = False,
) -> CheckTotals:
    out = {ln.key: LineOut(key=ln.key, gross=ln.gross) for ln in lines}
    rates = {ln.key: ln.tax_rate_bp for ln in lines}
    amounts: list[int] = [0] * len(discounts)

    # 1. Item discounts and comps.
    for i, d in enumerate(discounts):
        if d.line_key is None or d.line_key not in out:
            continue
        line = out[d.line_key]
        if d.comp:
            amount = line.net
        elif d.kind == "percent":
            amount = min(percent_of(line.net, d.value), line.net)
        else:
            amount = min(d.value, line.net)
        line.discount += amount
        amounts[i] = amount

    # 2. Check discounts.
    keys = list(out)
    for i, d in enumerate(discounts):
        if d.line_key is not None:
            continue
        if d.kind == "percent" or d.comp:
            bp = BP if d.comp else min(d.value, BP)
            parts = [min(percent_of(out[k].net, bp), out[k].net) for k in keys]
        else:
            remaining = sum(out[k].net for k in keys)
            parts = allocate(min(d.value, remaining), [out[k].net for k in keys])
        for k, part in zip(keys, parts, strict=True):
            out[k].discount += part
        amounts[i] = sum(parts)

    # 3. Service charge on the discounted subtotal.
    net_total = sum(line.net for line in out.values())
    sc_total = percent_of(net_total, service_charge_bp) if service_charge_bp else 0
    for k, part in zip(keys, allocate(sc_total, [out[k].net for k in keys]), strict=True):
        out[k].service_charge = part

    # 4. Tax per line, rounded half-up per line.
    for k in keys:
        line = out[k]
        base = line.net + (line.service_charge if service_charge_taxable else 0)
        rate = rates[k]
        if rate == 0 or base == 0:
            line.tax = 0
        elif prices_include_tax:
            line.tax = base - round_half_up(Decimal(base) * BP / (BP + rate))
        else:
            line.tax = percent_of(base, rate)
        line.total = line.net + line.service_charge + (0 if prices_include_tax else line.tax)

    return CheckTotals(
        lines=out,
        discount_amounts=amounts,
        subtotal=sum(line.gross for line in out.values()),
        discount_total=sum(line.discount for line in out.values()),
        service_charge_total=sc_total,
        tax_total=sum(line.tax for line in out.values()),
        total=sum(line.total for line in out.values()),
    )
