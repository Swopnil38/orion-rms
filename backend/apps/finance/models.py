"""Operating expenses entered by managers for the P&L (FIN-05).

Expenses are voided, never deleted, so the P&L for a past period can always be explained.
"""

from django.db import models

from apps.core.models import LocationModel
from apps.core.money import MoneyField


class ExpenseCategory(models.TextChoices):
    RENT = "rent", "Rent"
    UTILITIES = "utilities", "Utilities"
    MARKETING = "marketing", "Marketing"
    REPAIRS = "repairs", "Repairs and maintenance"
    SUPPLIES = "supplies", "Supplies"
    OTHER = "other", "Other"


class OperatingExpense(LocationModel):
    """An amount spent over [period_start, period_end] (inclusive), spread evenly per day."""

    category = models.CharField(max_length=16, choices=ExpenseCategory.choices)
    amount = MoneyField()
    period_start = models.DateField()
    period_end = models.DateField()
    note = models.CharField(max_length=200, blank=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(
        "accounts.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        indexes = [models.Index(fields=["location", "period_start", "period_end"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(period_end__gte=models.F("period_start")),
                name="operatingexpense_period_order",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0), name="operatingexpense_amount_positive"
            ),
        ]
