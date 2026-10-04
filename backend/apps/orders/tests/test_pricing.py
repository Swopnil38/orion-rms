"""POS-06 AC: money is integer cents, rounding half-up per line, tested against fixtures."""

import json
from pathlib import Path

import pytest

from apps.orders.pricing import DiscountIn, LineIn, allocate, price

FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "pricing.json").read_text())


@pytest.mark.parametrize("case", FIXTURES, ids=[c["name"] for c in FIXTURES])
def test_pos06_pricing_fixtures(case) -> None:
    result = price(
        [LineIn(**ln) for ln in case["lines"]],
        [DiscountIn(**d) for d in case["discounts"]],
        prices_include_tax=case.get("prices_include_tax", False),
        service_charge_bp=case.get("service_charge_bp", 0),
        service_charge_taxable=case.get("service_charge_taxable", False),
    )
    expect = case["expect"]
    for key in ("subtotal", "discount_total", "service_charge_total", "tax_total", "total"):
        if key in expect:
            assert getattr(result, key) == expect[key], key
    if "discount_amounts" in expect:
        assert result.discount_amounts == expect["discount_amounts"]
    for line_key, fields in expect.get("lines", {}).items():
        for f, v in fields.items():
            assert getattr(result.lines[line_key], f) == v, (line_key, f)
    # Invariants: everything is an int and the parts add up.
    assert all(isinstance(getattr(result, k), int) for k in ("subtotal", "tax_total", "total"))
    assert result.total == sum(ln.total for ln in result.lines.values())


@pytest.mark.parametrize(
    ("amount", "weights"),
    [(100, [1, 1, 1]), (1, [5, 5]), (999, [3, 0, 7]), (0, [1, 2]), (7, [0, 0]), (-10, [1, 2])],
)
def test_allocate_sums_exactly(amount, weights) -> None:
    parts = allocate(amount, weights)
    assert sum(parts) == (amount if sum(weights) else 0)
    assert all(p == 0 for p, w in zip(parts, weights, strict=True) if w == 0)


def test_floats_are_rejected() -> None:
    from apps.core.money import percent_of

    with pytest.raises(TypeError):
        percent_of(10.5, 100)  # type: ignore[arg-type]
