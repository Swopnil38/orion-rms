"""Recommendations and forecasts (Architecture §7.5, PRD §5.10, PLT-07)."""

from django.db import models

from apps.core.models import LocationModel


class Domain(models.TextChoices):
    ATLAS = "atlas", "Demand & inventory"
    NEXUS = "nexus", "Kitchen"
    HOST = "host", "Front of house"
    SAGE = "sage", "Menu & pricing"
    VANGUARD = "vanguard", "Workforce"
    PULSE = "pulse", "Guests"
    VAULT = "vault", "Money & loss"
    OPERATIONS = "operations", "Operations"


class Severity(models.TextChoices):
    INFO = "info", "Info"
    WARNING = "warning", "Warning"
    CRITICAL = "critical", "Critical"


class RecommendationStatus(models.TextChoices):
    OPEN = "open", "Open"
    SNOOZED = "snoozed", "Snoozed"
    APPROVED = "approved", "Approved"  # executed by the owning domain
    DISMISSED = "dismissed", "Dismissed"
    EXPIRED = "expired", "Expired"


OPEN_STATUSES = (RecommendationStatus.OPEN, RecommendationStatus.SNOOZED)


class Recommendation(LocationModel):
    """Anything the intelligence layer (or the assistant) wants a person to look at or approve.

    Nothing is executed until a person approves it; the owning domain's service then runs with
    that person as the actor. ``view_permission`` decides who can see it in the feed.
    """

    domain = models.CharField(max_length=16, choices=Domain.choices)
    kind = models.CharField(max_length=48)
    severity = models.CharField(max_length=8, choices=Severity.choices, default=Severity.INFO)
    title = models.CharField(max_length=200)
    explanation = models.TextField()
    # What data, which rule or model, and the numbers behind it.
    evidence = models.JSONField(default=dict, blank=True)
    model_version = models.CharField(max_length=40)
    confidence_bp = models.PositiveIntegerField(null=True, blank=True)  # 0..10000
    # The draft action approved as-is (e.g. PO lines); empty for information-only alerts.
    payload = models.JSONField(default=dict, blank=True)
    view_permission = models.CharField(max_length=48)
    source = models.CharField(max_length=16, default="rule")  # rule | model | assistant | event
    status = models.CharField(
        max_length=10, choices=RecommendationStatus.choices, default=RecommendationStatus.OPEN
    )
    dedupe_key = models.CharField(max_length=160)
    expires_at = models.DateTimeField(null=True, blank=True)
    snoozed_until = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    feedback = models.CharField(max_length=200, blank=True)  # why it was dismissed
    result = models.JSONField(default=dict, blank=True)  # what approving created

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["location", "dedupe_key"], name="recommendation_dedupe")
        ]
        indexes = [models.Index(fields=["location", "status", "created_at"])]


class Forecast(LocationModel):
    """A stored forecast so accuracy can be measured against actuals (Architecture §7.5)."""

    subject = models.CharField(max_length=16)  # item | covers | sales
    subject_id = models.UUIDField(null=True, blank=True)  # menu item id for subject=item
    day = models.DateField()
    hour = models.PositiveSmallIntegerField(null=True, blank=True)  # null = whole day
    value = models.DecimalField(max_digits=12, decimal_places=2)
    lower = models.DecimalField(max_digits=12, decimal_places=2)
    upper = models.DecimalField(max_digits=12, decimal_places=2)
    model_version = models.CharField(max_length=40)
    inputs = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["location", "subject", "subject_id", "day", "hour", "model_version"],
                name="forecast_unique",
                nulls_distinct=False,
            )
        ]


class SageSettings(LocationModel):
    """Per-location AI-SAGE switches (POS-10)."""

    upsell_enabled = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["location"], name="sagesettings_unique")]


class UpsellAcceptance(LocationModel):
    """A cashier tapped a "goes well with" suggestion (POS-10 acceptance tracking).

    Unique per check, base item and suggested item so a retried tap never double-counts."""

    check_id = models.UUIDField()
    item_id = models.UUIDField()  # the item the suggestion was shown for
    suggested_item_id = models.UUIDField()
    accepted_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["check_id", "item_id", "suggested_item_id"], name="upsellaccept_unique"
            )
        ]
        indexes = [models.Index(fields=["location", "created_at"])]
