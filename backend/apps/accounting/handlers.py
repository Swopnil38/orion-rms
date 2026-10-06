"""Finance events become ledger entries (FIN-06). Handlers run after the expense's transaction
commits; a failure is logged and the catch-up task (``post_missing_expenses``) books it later."""

from __future__ import annotations

from apps.core.events import subscribe
from apps.finance.events import ExpenseSaved, ExpenseVoided
from apps.tenancy import selectors as tenancy

from . import ledger_services


@subscribe(ExpenseSaved)
def on_expense_saved(event: ExpenseSaved) -> None:
    location = tenancy.get_location(event.location_id)
    if location is None or location.organization_id != event.organization_id:
        return
    ledger_services.post_expense(
        location=location,
        expense_id=event.expense_id,
        category=event.category,
        amount=event.amount,
        period_start=event.period_start,
        note=event.note,
        event_id=event.event_id,
        actor=_actor(event.actor_id),
    )


@subscribe(ExpenseVoided)
def on_expense_voided(event: ExpenseVoided) -> None:
    location = tenancy.get_location(event.location_id)
    if location is None or location.organization_id != event.organization_id:
        return
    ledger_services.void_expense_entry(
        location=location, expense_id=event.expense_id, actor=_actor(event.actor_id)
    )


def _actor(user_id: int | None) -> object | None:
    """The acting user, looked up through the auth user model (no ``accounts.models`` import)."""
    if user_id is None:
        return None
    from django.contrib.auth import get_user_model

    return get_user_model().objects.filter(pk=user_id).first()
