"""AI-ATLAS: demand forecast, prep list and suggested purchase orders (PRD §5.10)."""

from __future__ import annotations

from datetime import date
from typing import Any

from .forecast import generate_forecasts
from .prep import generate_prep_list
from .purchasing import generate_purchase_suggestions


def generate(location: Any, as_of: date) -> int:
    """Nightly ATLAS run for business day ``as_of``: forecast the next two weeks, then build
    today's prep list and the suggested orders. Returns recommendations raised."""
    generate_forecasts(location, as_of)
    generate_prep_list(location, as_of)
    return generate_purchase_suggestions(location, as_of)


__all__ = ["generate", "generate_forecasts", "generate_prep_list", "generate_purchase_suggestions"]
