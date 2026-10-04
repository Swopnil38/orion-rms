from typing import Any

from rest_framework import serializers

from apps.core.api.base import MoneyField

from .. import registry


class RecommendationSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    domain = serializers.CharField()
    kind = serializers.CharField()
    severity = serializers.CharField()
    title = serializers.CharField()
    explanation = serializers.CharField()
    evidence = serializers.JSONField()
    model_version = serializers.CharField()
    confidence_bp = serializers.IntegerField(allow_null=True)
    payload = serializers.JSONField()
    source = serializers.CharField()  # type: ignore[assignment]
    status = serializers.CharField()
    actionable = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField()
    expires_at = serializers.DateTimeField(allow_null=True)
    snoozed_until = serializers.DateTimeField(allow_null=True)
    decided_by_name = serializers.CharField(source="decided_by.full_name", default="")
    decided_at = serializers.DateTimeField(allow_null=True)
    feedback = serializers.CharField()
    result = serializers.JSONField()

    def get_actionable(self, obj: Any) -> bool:
        return registry.action_for(obj.kind) is not None


class RecommendationPageSerializer(serializers.Serializer):
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = RecommendationSerializer(many=True)


class FeedFilterSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=["open", "snoozed", "approved", "dismissed", "expired", "all"], default="open"
    )
    domain = serializers.CharField(required=False, max_length=16)
    severity = serializers.ChoiceField(choices=["info", "warning", "critical"], required=False)


class ApproveSerializer(serializers.Serializer):
    payload = serializers.JSONField(required=False)


class DismissSerializer(serializers.Serializer):
    feedback = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class SnoozeSerializer(serializers.Serializer):
    until = serializers.DateTimeField()


class SummarySerializer(serializers.Serializer):
    open = serializers.IntegerField()
    critical = serializers.IntegerField()


# --- AI-ATLAS forecast ---------------------------------------------------------------------------


class EstimateSerializer(serializers.Serializer):
    value = serializers.DecimalField(max_digits=12, decimal_places=2)
    lower = serializers.DecimalField(max_digits=12, decimal_places=2)
    upper = serializers.DecimalField(max_digits=12, decimal_places=2)


class HourEstimateSerializer(EstimateSerializer):
    hour = serializers.IntegerField()


class ItemEstimateSerializer(EstimateSerializer):
    item_id = serializers.UUIDField()
    name = serializers.CharField()


class SalesEstimateSerializer(serializers.Serializer):
    value = MoneyField()
    lower = MoneyField()
    upper = MoneyField()


class ForecastSerializer(serializers.Serializer):
    day = serializers.DateField()
    model_version = serializers.CharField()
    generated_at = serializers.DateTimeField(allow_null=True)
    covers = EstimateSerializer(allow_null=True)
    sales = SalesEstimateSerializer(allow_null=True)  # null without reports.view
    covers_by_hour = HourEstimateSerializer(many=True)
    top_items = ItemEstimateSerializer(many=True)
    inputs = serializers.JSONField()  # baseline days, holiday and weather adjustments
