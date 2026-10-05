"""Customer-facing display (POS-11): which check the location's display is showing."""

from django.db import models

from apps.core.models import LocationModel


class CustomerDisplay(LocationModel):
    """One row per location: the check the cashier last presented to the customer.

    Only a pointer. Lines and totals are read live from the check, so the display can never show
    a price the POS does not have.
    """

    check_ref = models.ForeignKey(
        "orders.Check",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        db_column="check_id",
    )
    presented_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["location"], name="customerdisplay_one_per_location")
        ]
