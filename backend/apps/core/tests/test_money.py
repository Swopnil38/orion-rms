"""POS-06 groundwork: money is integer minor units, rounded half-up per line."""

from decimal import Decimal

import pytest

from apps.core.money import Money, MoneyField, multiply, percent_of, round_half_up


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (Decimal("0"), 0),
        (Decimal("0.5"), 1),
        (Decimal("1.4999"), 1),
        (Decimal("2.5"), 3),
        (Decimal("-2.5"), -3),
        (Decimal("1234.5"), 1235),
    ],
)
def test_round_half_up(value: Decimal, expected: int) -> None:
    assert round_half_up(value) == expected


def test_round_half_up_rejects_float() -> None:
    with pytest.raises(TypeError):
        round_half_up(2.5)  # type: ignore[arg-type]


def test_percent_of_uses_basis_points() -> None:
    # 8.88% of $12.50 = 111.0 cents
    assert percent_of(1250, 888) == 111  # 8.88%
    assert percent_of(1250, 0) == 0
    assert percent_of(999, 5000) == 500  # 499.5 -> 500


def test_multiply_by_quantity() -> None:
    assert multiply(333, Decimal("1.5")) == 500  # 499.5 -> 500
    assert multiply(1250, 3) == 3750


def test_money_rejects_float_and_mixed_currency() -> None:
    with pytest.raises(TypeError):
        Money(12.5, "USD")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Money(100, "USD") + Money(100, "EUR")
    assert (Money(100, "USD") + Money(250, "USD")).as_dict() == {"amount": 350, "currency": "USD"}


def test_money_field_rejects_float() -> None:
    with pytest.raises(TypeError):
        MoneyField().get_prep_value(1.5)
