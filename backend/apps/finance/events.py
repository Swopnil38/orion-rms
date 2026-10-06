"""Finance domain events. The in-house ledger (accounting) subscribes to post expenses."""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from apps.core.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class ExpenseSaved(DomainEvent):
    """An operating expense was created or edited (amounts in integer minor units)."""

    organization_id: UUID
    location_id: UUID
    expense_id: UUID
    category: str
    amount: int
    period_start: date
    period_end: date
    note: str
    actor_id: int | None
    is_edit: bool


@dataclass(frozen=True, kw_only=True)
class ExpenseVoided(DomainEvent):
    organization_id: UUID
    location_id: UUID
    expense_id: UUID
    actor_id: int | None
