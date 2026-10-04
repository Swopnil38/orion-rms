from __future__ import annotations

from typing import Any

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.core.api.base import MONEY_SCHEMA, MoneyField

from ..models import ExpenseCategory


class ExpenseSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    category = serializers.CharField()
    amount = MoneyField()
    period_start = serializers.DateField()
    period_end = serializers.DateField()
    note = serializers.CharField()
    created_by_name = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField()

    def get_created_by_name(self, obj: Any) -> str:
        return obj.created_by.full_name if obj.created_by_id else ""


class ExpenseWriteSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=ExpenseCategory.choices)
    amount = MoneyField()
    month = serializers.RegexField(
        r"^\d{4}-(0[1-9]|1[0-2])$",
        required=False,
        allow_blank=True,
        help_text="A calendar month (YYYY-MM); or give period_start and period_end.",
    )
    period_start = serializers.DateField(required=False, allow_null=True)
    period_end = serializers.DateField(required=False, allow_null=True)
    note = serializers.CharField(max_length=200, required=False, allow_blank=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        has_range = attrs.get("period_start") and attrs.get("period_end")
        if not self.partial and not attrs.get("month") and not has_range:
            raise serializers.ValidationError({"month": ["Give a month or a start and end date."]})
        return attrs


class ExpenseLineSerializer(serializers.Serializer):
    category = serializers.CharField()
    label = serializers.CharField()  # type: ignore[assignment]
    amount = MoneyField()


class PnLSerializer(serializers.Serializer):
    location_id = serializers.UUIDField(allow_null=True)
    name = serializers.CharField()
    currency = serializers.CharField()
    start = serializers.DateField()
    end = serializers.DateField()
    revenue = MoneyField()
    cogs = MoneyField()
    gross_profit = MoneyField()
    labor = MoneyField()
    prime_cost = MoneyField()
    expenses = ExpenseLineSerializer(many=True)
    operating_expenses = MoneyField()
    net_operating_income = MoneyField()
    cogs_percent_bp = serializers.IntegerField(allow_null=True)
    labor_percent_bp = serializers.IntegerField(allow_null=True)
    prime_cost_percent_bp = serializers.IntegerField(allow_null=True)
    operating_expenses_percent_bp = serializers.IntegerField(allow_null=True)
    net_operating_income_percent_bp = serializers.IntegerField(allow_null=True)


class OrgPnLSerializer(serializers.Serializer):
    organization_id = serializers.UUIDField()
    total = PnLSerializer()
    locations = PnLSerializer(many=True)


class LocationOverviewSerializer(serializers.Serializer):
    location_id = serializers.UUIDField()
    location_name = serializers.CharField()
    organization_id = serializers.UUIDField()
    organization_name = serializers.CharField()
    currency = serializers.CharField()
    business_day = serializers.DateField()
    net_sales = serializers.SerializerMethodField()
    open_sales = serializers.SerializerMethodField()
    labor_cost = serializers.SerializerMethodField()
    checks = serializers.IntegerField()
    covers = serializers.IntegerField()
    open_checks = serializers.IntegerField()
    labor_percent_bp = serializers.IntegerField(allow_null=True)
    open_alerts = serializers.IntegerField(allow_null=True)

    # Each row carries its own location's currency.
    def _money(self, obj: Any, name: str) -> dict[str, Any]:
        return {"amount": int(getattr(obj, name)), "currency": obj.currency}

    @extend_schema_field(MONEY_SCHEMA)
    def get_net_sales(self, obj: Any) -> dict[str, Any]:
        return self._money(obj, "net_sales")

    @extend_schema_field(MONEY_SCHEMA)
    def get_open_sales(self, obj: Any) -> dict[str, Any]:
        return self._money(obj, "open_sales")

    @extend_schema_field(MONEY_SCHEMA)
    def get_labor_cost(self, obj: Any) -> dict[str, Any]:
        return self._money(obj, "labor_cost")
