from __future__ import annotations

from typing import Any

from rest_framework import serializers

from apps.core.api.base import MoneyField


class ProfileSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20, allow_blank=True, required=False)
    emergency_contact_name = serializers.CharField(max_length=120, allow_blank=True, required=False)
    emergency_contact_phone = serializers.CharField(max_length=20, allow_blank=True, required=False)
    hire_date = serializers.DateField(allow_null=True, required=False)
    notes = serializers.CharField(allow_blank=True, required=False)


class WageRateSerializer(serializers.Serializer):
    role = serializers.CharField(max_length=20)
    hourly_rate = MoneyField()
    effective_from = serializers.DateField()


class CertificationSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(max_length=80)
    expires_on = serializers.DateField(allow_null=True, required=False)


class DocumentSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    content_type = serializers.CharField()
    size = serializers.IntegerField()
    created_at = serializers.DateTimeField()


class DocumentUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    name = serializers.CharField(max_length=120, required=False, allow_blank=True)


class EmployeeSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    public_id = serializers.UUIDField(help_text="Stable public id; used by owner-only actions.")
    name = serializers.CharField()
    email = serializers.EmailField()
    roles = serializers.ListField(child=serializers.CharField())
    profile = ProfileSerializer(allow_null=True)
    wage_rates = WageRateSerializer(many=True, allow_null=True)
    certifications = CertificationSerializer(many=True)


class DaypartSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=20)
    start = serializers.RegexField(r"^\d{2}:\d{2}$")
    end = serializers.RegexField(r"^\d{2}:\d{2}$")


class RoleStandardSerializer(serializers.Serializer):
    covers_per_hour = serializers.IntegerField(min_value=1, max_value=500)
    min_staff = serializers.IntegerField(min_value=0, max_value=50)
    certification = serializers.CharField(max_length=80, allow_blank=True, required=False)


class LaborStandardsSerializer(serializers.Serializer):
    """STF-07: what one person covers per hour, by role, and the dayparts to staff."""

    dayparts = DaypartSerializer(many=True)
    roles = serializers.DictField(child=RoleStandardSerializer())


class LaborSettingsSerializer(serializers.Serializer):
    weekly_overtime_hours = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0)
    daily_overtime_hours = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, allow_null=True
    )
    overtime_multiplier_bp = serializers.IntegerField(min_value=10_000, max_value=30_000)
    min_rest_hours = serializers.DecimalField(max_digits=4, decimal_places=2, min_value=0)
    early_clock_in_grace_minutes = serializers.IntegerField(min_value=0, max_value=120)
    geofence_lat = serializers.DecimalField(max_digits=9, decimal_places=6, allow_null=True)
    geofence_lng = serializers.DecimalField(max_digits=9, decimal_places=6, allow_null=True)
    geofence_radius_m = serializers.IntegerField(min_value=20, max_value=5000)
    tip_pool_method = serializers.ChoiceField(choices=["none", "hours", "points"])
    tip_pool_role_points = serializers.DictField(child=serializers.IntegerField(min_value=0))
    labor_standards = LaborStandardsSerializer()


class AvailabilityRowSerializer(serializers.Serializer):
    weekday = serializers.IntegerField(min_value=0, max_value=6)
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()


class AvailabilityWriteSerializer(serializers.Serializer):
    rows = AvailabilityRowSerializer(many=True)


class TimeOffSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    user_id = serializers.IntegerField(read_only=True)
    user_name = serializers.CharField(source="user.full_name", read_only=True)
    starts_on = serializers.DateField()
    ends_on = serializers.DateField()
    reason = serializers.CharField(max_length=200, allow_blank=True, required=False, default="")
    status = serializers.CharField(read_only=True)


class DecisionSerializer(serializers.Serializer):
    approve = serializers.BooleanField()


class ShiftSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    user_id = serializers.IntegerField(allow_null=True, required=False)
    user_name = serializers.SerializerMethodField()
    role = serializers.CharField(max_length=20)
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    break_minutes = serializers.IntegerField(min_value=0, max_value=240, default=0)
    notes = serializers.CharField(max_length=200, allow_blank=True, required=False, default="")
    status = serializers.CharField(read_only=True)
    conflicts = serializers.SerializerMethodField()

    def get_user_name(self, obj: Any) -> str:
        user = getattr(obj, "user", None)
        return str(user.full_name) if user is not None else ""

    def get_conflicts(self, obj: Any) -> list[str]:
        return list(self.context.get("conflicts", {}).get(getattr(obj, "id", None), []))


class WeekSerializer(serializers.Serializer):
    week_start = serializers.DateField()
    published_at = serializers.DateTimeField(allow_null=True)
    forecast_sales = MoneyField()
    labor_cost = MoneyField()
    labor_percent_bp = serializers.IntegerField(allow_null=True)
    scheduled_minutes = serializers.IntegerField()
    shifts = ShiftSerializer(many=True)


class WeekRefSerializer(serializers.Serializer):
    week = serializers.DateField()


class CopyWeekSerializer(serializers.Serializer):
    from_week = serializers.DateField()
    to_week = serializers.DateField()


class ForecastSerializer(serializers.Serializer):
    week = serializers.DateField()
    forecast_sales = MoneyField()


class TemplateSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(max_length=60)
    role = serializers.CharField(max_length=20)
    weekday = serializers.IntegerField(min_value=0, max_value=6)
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()
    break_minutes = serializers.IntegerField(min_value=0, default=0)


class SwapSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    shift = ShiftSerializer()
    offered_by_id = serializers.IntegerField(allow_null=True)
    claimed_by_id = serializers.IntegerField(allow_null=True)
    claimed_by_name = serializers.SerializerMethodField()
    status = serializers.CharField()

    def get_claimed_by_name(self, obj: Any) -> str:
        user = getattr(obj, "claimed_by", None)
        return str(user.full_name) if user is not None else ""


class ClockSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["in", "out", "break_start", "break_end"])
    role = serializers.CharField(max_length=20, required=False)
    lat = serializers.DecimalField(max_digits=9, decimal_places=6, required=False, allow_null=True)
    lng = serializers.DecimalField(max_digits=9, decimal_places=6, required=False, allow_null=True)
    paid = serializers.BooleanField(default=False)
    approval_token = serializers.CharField(required=False, allow_blank=True, max_length=200)


class BreakSerializer(serializers.Serializer):
    started_at = serializers.DateTimeField()
    ended_at = serializers.DateTimeField(allow_null=True)
    paid = serializers.BooleanField()


class TimeEntrySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    user_id = serializers.IntegerField()
    user_name = serializers.CharField(source="user.full_name")
    role = serializers.CharField()
    business_day = serializers.DateField()
    clock_in = serializers.DateTimeField()
    clock_out = serializers.DateTimeField(allow_null=True)
    source = serializers.CharField()  # type: ignore[assignment]
    edited = serializers.BooleanField()
    breaks = BreakSerializer(many=True)


class TimeEntryEditSerializer(serializers.Serializer):
    clock_in = serializers.DateTimeField(required=False)
    clock_out = serializers.DateTimeField(required=False, allow_null=True)
    role = serializers.CharField(max_length=20, required=False)
    reason = serializers.CharField(max_length=200)


class TimeEntryAddSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    role = serializers.CharField(max_length=20)
    clock_in = serializers.DateTimeField()
    clock_out = serializers.DateTimeField()
    reason = serializers.CharField(max_length=200)


class TimesheetRowSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    name = serializers.CharField()
    regular_minutes = serializers.IntegerField()
    overtime_minutes = serializers.IntegerField()
    regular_pay = MoneyField()
    overtime_pay = MoneyField()
    total_pay = MoneyField()
    days = serializers.DictField(child=serializers.IntegerField())


class MeSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    name = serializers.CharField()
    roles = serializers.ListField(child=serializers.CharField())
    clocked_in = TimeEntrySerializer(allow_null=True)
    on_break = serializers.BooleanField()
    upcoming_shifts = ShiftSerializer(many=True)
