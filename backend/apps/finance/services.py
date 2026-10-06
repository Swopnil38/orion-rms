"""Operating expenses (FIN-05): enter, edit and void. Every change is audited."""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.core import errors
from apps.core.events import publish

from .events import ExpenseSaved, ExpenseVoided
from .models import ExpenseCategory, OperatingExpense

MAX_EXPENSE_DAYS = 366


def month_bounds(month: str) -> tuple[date, date]:
    """``"2026-10"`` → (2026-10-01, 2026-10-31)."""
    try:
        year, number = (int(p) for p in month.split("-"))
        last = calendar.monthrange(year, number)[1]
        return date(year, number, 1), date(year, number, last)
    except (ValueError, TypeError):
        raise errors.ValidationError(fields={"month": ["Use YYYY-MM."]}) from None


def _audit_view(expense: OperatingExpense) -> dict[str, Any]:
    return {
        "category": expense.category,
        "amount": int(expense.amount),
        "period_start": expense.period_start.isoformat(),
        "period_end": expense.period_end.isoformat(),
        "note": expense.note,
    }


def _apply(expense: OperatingExpense, data: dict[str, Any]) -> None:
    if "category" in data:
        if data["category"] not in ExpenseCategory.values:
            raise errors.ValidationError(fields={"category": ["Unknown category."]})
        expense.category = data["category"]
    if "amount" in data:
        amount = data["amount"]
        if isinstance(amount, bool) or not isinstance(amount, int):
            raise TypeError("amount must be integer minor units")
        if amount <= 0:
            raise errors.ValidationError(fields={"amount": ["Enter an amount above zero."]})
        expense.amount = amount
    if data.get("month"):
        expense.period_start, expense.period_end = month_bounds(str(data["month"]))
    else:
        if data.get("period_start"):
            expense.period_start = data["period_start"]
        if data.get("period_end"):
            expense.period_end = data["period_end"]
    if "note" in data:
        expense.note = str(data["note"] or "").strip()[:200]
    if not expense.period_start or not expense.period_end:
        raise errors.ValidationError(
            "Give a month or a start and end date.",
            fields={"month": ["Give a month or a start and end date."]},
        )
    if expense.period_end < expense.period_start:
        raise errors.ValidationError(fields={"period_end": ["The end is before the start."]})
    if (expense.period_end - expense.period_start).days >= MAX_EXPENSE_DAYS:
        raise errors.ValidationError(fields={"period_end": ["Enter at most one year at a time."]})


@transaction.atomic
def save_expense(
    *,
    location: Any,
    data: dict[str, Any],
    actor: Any,
    expense: OperatingExpense | None = None,
) -> OperatingExpense:
    """Create or edit an operating expense for ``location``.

    The period is a calendar ``month`` ("YYYY-MM") or ``period_start``/``period_end``
    (inclusive). The P&L spreads the amount evenly over the days of that period.
    """
    if expense is not None:
        expense = OperatingExpense.objects.select_for_update().get(pk=expense.pk)
        if expense.voided_at is not None:
            raise errors.InvalidTransition("This expense was deleted.", code="expense_voided")
        before: dict[str, Any] | None = _audit_view(expense)
        target = expense
    else:
        before = None
        if not data.get("category"):
            raise errors.ValidationError(fields={"category": ["Pick a category."]})
        if "amount" not in data:
            raise errors.ValidationError(fields={"amount": ["Enter an amount."]})
        target = OperatingExpense(
            organization_id=location.organization_id,
            location=location,
            created_by=actor if getattr(actor, "pk", None) else None,
        )
    _apply(target, data)
    target.save()
    audit.record(
        organization_id=location.organization_id,
        location_id=location.id,
        actor_id=getattr(actor, "pk", None),
        action="finance.expense_updated" if before else "finance.expense_created",
        object_type="operating_expense",
        object_id=str(target.id),
        before=before,
        after=_audit_view(target),
    )
    publish(
        ExpenseSaved(
            organization_id=target.organization_id,
            location_id=location.id,
            expense_id=target.id,
            category=target.category,
            amount=int(target.amount),
            period_start=target.period_start,
            period_end=target.period_end,
            note=target.note,
            actor_id=getattr(actor, "pk", None),
            is_edit=before is not None,
        )
    )
    return target


@transaction.atomic
def void_expense(*, expense: OperatingExpense, actor: Any) -> OperatingExpense:
    """Remove an expense from the P&L. The row is kept (voided) so history stays explainable."""
    expense = OperatingExpense.objects.select_for_update().get(pk=expense.pk)
    if expense.voided_at is not None:
        return expense
    expense.voided_at = timezone.now()
    expense.voided_by = actor if getattr(actor, "pk", None) else None
    expense.save(update_fields=["voided_at", "voided_by", "updated_at"])
    audit.record(
        organization_id=expense.organization_id,
        location_id=expense.location_id,
        actor_id=getattr(actor, "pk", None),
        action="finance.expense_voided",
        object_type="operating_expense",
        object_id=str(expense.id),
        before=_audit_view(expense),
    )
    publish(
        ExpenseVoided(
            organization_id=expense.organization_id,
            location_id=expense.location_id,
            expense_id=expense.id,
            actor_id=getattr(actor, "pk", None),
        )
    )
    return expense
