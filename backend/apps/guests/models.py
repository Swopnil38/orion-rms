"""Guest records and visits (GST-01) and personal-data requests (GST-06)."""

from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.models import TenantModel
from apps.core.money import MoneyField


class Guest(TenantModel):
    """A guest of the organization (shared across its locations). PII is kept minimal."""

    first_name = models.CharField(max_length=80, blank=True)
    last_name = models.CharField(max_length=80, blank=True)
    phone = models.CharField(max_length=20, blank=True, db_index=True)  # E.164
    email = models.EmailField(blank=True, db_index=True)
    notes = models.TextField(blank=True)
    allergies = ArrayField(models.CharField(max_length=40), default=list, blank=True)
    tags = ArrayField(models.CharField(max_length=40), default=list, blank=True)
    visit_count = models.PositiveIntegerField(default=0)
    no_show_count = models.PositiveIntegerField(default=0)
    last_visit_at = models.DateTimeField(null=True, blank=True)
    marketing_consent = models.BooleanField(default=False)
    anonymized_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["organization", "last_name", "first_name"])]

    @property
    def display_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip() or self.phone or self.email


class VisitSource(models.TextChoices):
    RESERVATION = "reservation", "Reservation"
    WALK_IN = "walk_in", "Walk-in"
    CHECK = "check", "Check"


class GuestVisit(TenantModel):
    guest = models.ForeignKey(Guest, on_delete=models.CASCADE, related_name="visits")
    location = models.ForeignKey("tenancy.Location", on_delete=models.PROTECT, related_name="+")
    source = models.CharField(max_length=16, choices=VisitSource.choices)
    source_id = models.CharField(max_length=64)
    visited_at = models.DateTimeField()
    covers = models.PositiveSmallIntegerField(default=1)
    spend = MoneyField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["guest", "source", "source_id"], name="guestvisit_unique_source"
            )
        ]
