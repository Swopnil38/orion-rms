"""Money is integer minor units (cents) plus the location's currency (Architecture §5.1).

Never use floats for money. Use ``Decimal`` only transiently for arithmetic such as tax rates
or quantities, then round half-up back to integer minor units with ``round_half_up``.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db import models


class MoneyField(models.BigIntegerField):
    """An amount in integer minor units. Currency comes from the owning location."""

    description = "Money amount in integer minor units"

    def to_python(self, value: Any) -> Any:
        if isinstance(value, float):
            raise TypeError("Money must never be a float; use integer minor units.")
        return super().to_python(value)

    def get_prep_value(self, value: Any) -> Any:
        if isinstance(value, float):
            raise TypeError("Money must never be a float; use integer minor units.")
        return super().get_prep_value(value)


def round_half_up(value: Decimal) -> int:
    """Round a Decimal amount of minor units to an int, half away from zero."""
    if not isinstance(value, Decimal):
        raise TypeError("round_half_up expects a Decimal")
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _reject_float(*values: object) -> None:
    if any(isinstance(v, float) for v in values):
        raise TypeError("Money must never be a float; use integer minor units.")


def multiply(amount: int, factor: Decimal | int) -> int:
    """Multiply minor units by a quantity or rate, rounding half-up (one rounding per line)."""
    _reject_float(amount, factor)
    return round_half_up(Decimal(amount) * Decimal(factor))


def percent_of(amount: int, basis_points: int) -> int:
    """``basis_points`` of ``amount`` (1% = 100 bp), rounded half-up."""
    _reject_float(amount, basis_points)
    return round_half_up(Decimal(amount) * Decimal(basis_points) / Decimal(10_000))


@dataclass(frozen=True, slots=True)
class Money:
    amount: int
    currency: str

    def __post_init__(self) -> None:
        if not isinstance(self.amount, int) or isinstance(self.amount, bool):
            raise TypeError("Money.amount must be an int of minor units")
        if len(self.currency) != 3:
            raise ValueError("currency must be an ISO 4217 code")

    def __add__(self, other: Money) -> Money:
        if other.currency != self.currency:
            raise ValueError("Cannot add amounts in different currencies")
        return Money(self.amount + other.amount, self.currency)

    def as_dict(self) -> dict[str, Any]:
        return {"amount": self.amount, "currency": self.currency}
