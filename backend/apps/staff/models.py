"""Employees, scheduling and time (STF-01..06).

A staff member is an ``accounts.User`` with a role at a location. Wage rates, documents and
certifications hang off the user per organization. Documents are encrypted before storage.
"""

from django.db import models

from apps.core.models import LocationModel, TenantModel
from apps.core.money import MoneyField


class StaffProfile(TenantModel):
    user = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="+")
    phone = models.CharField(max_length=20, blank=True)
    emergency_contact_name = models.CharField(max_length=120, blank=True)
    emergency_contact_phone = models.CharField(max_length=20, blank=True)
    hire_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "user"], name="staffprofile_unique")
        ]


class WageRate(LocationModel):
    """Hourly rate for one role at one location, from a date (STF-01)."""

    user = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="+")
    role = models.CharField(max_length=20)
    hourly_rate = MoneyField()
    effective_from = models.DateField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["location", "user", "role", "effective_from"], name="wagerate_unique"
            )
        ]


class Certification(TenantModel):
    user = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=80)
    expires_on = models.DateField(null=True, blank=True)


class EmployeeDocument(TenantModel):
    """An encrypted file (I-9, certificates...). Every download is audited."""

    user = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=120)
    content_type = models.CharField(max_length=100)
    size = models.PositiveIntegerField()
    storage_key = models.CharField(max_length=255)


class Availability(LocationModel):
    """Recurring weekly availability (STF-02). Weekday 0 = Monday."""

    user = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="+")
    weekday = models.PositiveSmallIntegerField()
    start_time = models.TimeField()
    end_time = models.TimeField()


class RequestStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    DENIED = "denied", "Denied"
    CANCELED = "canceled", "Canceled"


class TimeOffRequest(LocationModel):
    user = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="+")
    starts_on = models.DateField()
    ends_on = models.DateField()
    reason = models.CharField(max_length=200, blank=True)
    status = models.CharField(
        max_length=10, choices=RequestStatus.choices, default=RequestStatus.PENDING
    )
    decided_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)


def default_labor_standards() -> dict[str, object]:
    """Starting labor standards for assisted scheduling (STF-07). Each location tunes them.

    ``dayparts``: the service periods to staff (local times). ``roles``: for each scheduled role,
    how many covers one person handles per hour, the minimum on shift during any open daypart,
    and an optional certification name the person must hold (unexpired)."""
    return {
        "dayparts": [
            {"name": "lunch", "start": "11:00", "end": "15:00"},
            {"name": "dinner", "start": "17:00", "end": "22:00"},
        ],
        "roles": {
            "server": {"covers_per_hour": 12, "min_staff": 1, "certification": ""},
            "cook": {"covers_per_hour": 20, "min_staff": 1, "certification": ""},
            "host": {"covers_per_hour": 40, "min_staff": 0, "certification": ""},
        },
    }


class LaborSettings(LocationModel):
    """Per-location labor rules (STF-03, STF-05, STF-06). Defaults are configurable starting
    points, not legal advice; the location sets what applies to it."""

    weekly_overtime_hours = models.DecimalField(max_digits=5, decimal_places=2, default=40)
    daily_overtime_hours = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    overtime_multiplier_bp = models.PositiveIntegerField(default=15000)  # 1.5×
    min_rest_hours = models.DecimalField(max_digits=4, decimal_places=2, default=10)
    early_clock_in_grace_minutes = models.PositiveIntegerField(default=5)
    geofence_lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    geofence_lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    geofence_radius_m = models.PositiveIntegerField(default=150)
    tip_pool_method = models.CharField(max_length=8, default="none")  # none | hours | points
    tip_pool_role_points = models.JSONField(default=dict, blank=True)  # {"server": 10, ...}
    labor_standards = models.JSONField(default=default_labor_standards, blank=True)  # STF-07

    class Meta:
        constraints = [models.UniqueConstraint(fields=["location"], name="laborsettings_unique")]


class ScheduleWeek(LocationModel):
    week_start = models.DateField()  # Monday
    forecast_sales = MoneyField(default=0)  # manual in R1
    published_at = models.DateTimeField(null=True, blank=True)
    published_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["location", "week_start"], name="scheduleweek_unique")
        ]


class ShiftStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"


class Shift(LocationModel):
    week = models.ForeignKey(ScheduleWeek, on_delete=models.CASCADE, related_name="shifts")
    user = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )  # empty = open shift
    role = models.CharField(max_length=20)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    break_minutes = models.PositiveIntegerField(default=0)
    notes = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=10, choices=ShiftStatus.choices, default=ShiftStatus.DRAFT)

    class Meta:
        indexes = [models.Index(fields=["location", "starts_at"])]


class ShiftTemplate(LocationModel):
    name = models.CharField(max_length=60)
    role = models.CharField(max_length=20)
    weekday = models.PositiveSmallIntegerField()
    start_time = models.TimeField()
    end_time = models.TimeField()  # earlier than start = ends next day
    break_minutes = models.PositiveIntegerField(default=0)


class SwapStatus(models.TextChoices):
    OFFERED = "offered", "Offered"
    CLAIMED = "claimed", "Claimed"
    APPROVED = "approved", "Approved"
    DENIED = "denied", "Denied"
    CANCELED = "canceled", "Canceled"


class ShiftSwap(LocationModel):
    """A shift offered up (or an open shift) and who claimed it; a manager approves (STF-04)."""

    shift = models.ForeignKey(Shift, on_delete=models.CASCADE, related_name="swaps")
    offered_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    claimed_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    status = models.CharField(max_length=10, choices=SwapStatus.choices, default=SwapStatus.OFFERED)
    decided_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )


class TimeEntry(LocationModel):
    """One clocked shift (STF-05). Breaks are separate rows."""

    user = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    role = models.CharField(max_length=20)
    shift = models.ForeignKey(
        Shift, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    business_day = models.DateField(db_index=True)
    clock_in = models.DateTimeField()
    clock_out = models.DateTimeField(null=True, blank=True)
    source = models.CharField(max_length=8)  # pos | app | manager
    approved_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    edited = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(clock_out__isnull=True),
                name="timeentry_one_open",
            )
        ]


class Break(TenantModel):
    entry = models.ForeignKey(TimeEntry, on_delete=models.CASCADE, related_name="breaks")
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    paid = models.BooleanField(default=False)
