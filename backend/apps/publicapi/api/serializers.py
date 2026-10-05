from __future__ import annotations

from typing import Any

from rest_framework import serializers

from ..models import DeliveryStatus
from ..services import EVENT_TYPES, MAX_RATE_LIMIT, SCOPES

# --- Management ----------------------------------------------------------------------------------


class ApiKeySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    prefix = serializers.CharField()
    scopes = serializers.ListField(child=serializers.CharField())
    rate_limit_per_minute = serializers.IntegerField()
    expires_at = serializers.DateTimeField(allow_null=True)
    last_used_at = serializers.DateTimeField(allow_null=True)
    revoked_at = serializers.DateTimeField(allow_null=True)
    created_at = serializers.DateTimeField()


class ApiKeyCreatedSerializer(ApiKeySerializer):
    key = serializers.CharField(help_text="The plaintext key. Shown once; store it now.")


class ApiKeyWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    scopes = serializers.ListField(child=serializers.ChoiceField(choices=SCOPES), min_length=1)
    rate_limit_per_minute = serializers.IntegerField(
        min_value=1, max_value=MAX_RATE_LIMIT, default=60
    )
    expires_at = serializers.DateTimeField(required=False, allow_null=True)


class EndpointSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    url = serializers.CharField()
    description = serializers.CharField()
    event_types = serializers.ListField(child=serializers.CharField())
    is_active = serializers.BooleanField()
    disabled_reason = serializers.CharField()
    consecutive_failures = serializers.IntegerField()
    created_at = serializers.DateTimeField()


class EndpointCreatedSerializer(EndpointSerializer):
    secret = serializers.CharField(help_text="The signing secret. Shown once; store it now.")


class EndpointWriteSerializer(serializers.Serializer):
    url = serializers.CharField(max_length=500)
    event_types = serializers.ListField(
        child=serializers.ChoiceField(choices=EVENT_TYPES), min_length=1
    )
    description = serializers.CharField(max_length=120, required=False, allow_blank=True)


class EndpointPatchSerializer(serializers.Serializer):
    url = serializers.CharField(max_length=500, required=False)
    event_types = serializers.ListField(
        child=serializers.ChoiceField(choices=EVENT_TYPES), min_length=1, required=False
    )
    description = serializers.CharField(max_length=120, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class AttemptSerializer(serializers.Serializer):
    number = serializers.IntegerField()
    status_code = serializers.IntegerField(allow_null=True)
    error = serializers.CharField()
    duration_ms = serializers.IntegerField()
    created_at = serializers.DateTimeField()


class DeliverySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    endpoint_id = serializers.UUIDField()
    event_id = serializers.UUIDField()
    event_type = serializers.CharField()
    status = serializers.ChoiceField(choices=DeliveryStatus.choices)
    attempts = serializers.IntegerField()
    next_attempt_at = serializers.DateTimeField(allow_null=True)
    last_status_code = serializers.IntegerField(allow_null=True)
    last_error = serializers.CharField()
    delivered_at = serializers.DateTimeField(allow_null=True)
    created_at = serializers.DateTimeField()


class DeliveryDetailSerializer(DeliverySerializer):
    payload = serializers.DictField()
    attempt_log = AttemptSerializer(many=True)


# --- Public API ----------------------------------------------------------------------------------


class PublicLocationSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    timezone = serializers.CharField()
    currency = serializers.CharField()


class PublicMenuSerializer(serializers.Serializer):
    currency = serializers.CharField()
    menus = serializers.ListField(child=serializers.DictField())
    categories = serializers.ListField(child=serializers.DictField())
    items = serializers.ListField(child=serializers.DictField())


class PublicLineSerializer(serializers.Serializer):
    item_id = serializers.UUIDField()
    name = serializers.CharField()
    quantity = serializers.IntegerField()
    unit_price = serializers.IntegerField()
    line_total = serializers.IntegerField()
    status = serializers.CharField()


class PublicCheckSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    number = serializers.IntegerField()
    business_day = serializers.DateField()
    mode = serializers.CharField()
    status = serializers.CharField()
    covers = serializers.IntegerField()
    opened_at = serializers.DateTimeField()
    closed_at = serializers.DateTimeField(allow_null=True)
    subtotal = serializers.IntegerField(help_text="Minor units")
    discount_total = serializers.IntegerField()
    service_charge_total = serializers.IntegerField()
    tax_total = serializers.IntegerField()
    total = serializers.IntegerField()
    tip_total = serializers.IntegerField()
    lines = PublicLineSerializer(many=True)


class PublicChecksPageSerializer(serializers.Serializer):
    currency = serializers.CharField()
    count = serializers.IntegerField()
    results = PublicCheckSerializer(many=True)


class PublicSalesDaySerializer(serializers.Serializer):
    business_day = serializers.DateField()
    checks = serializers.IntegerField()
    covers = serializers.IntegerField()
    gross = serializers.IntegerField()
    discounts = serializers.IntegerField()
    net = serializers.IntegerField()
    tax = serializers.IntegerField()
    tips = serializers.IntegerField()
    service_charges = serializers.IntegerField()
    by_category = serializers.ListField(child=serializers.DictField())
    by_tender = serializers.ListField(child=serializers.DictField())


class PublicSalesSerializer(serializers.Serializer):
    currency = serializers.CharField()
    days = PublicSalesDaySerializer(many=True)


class PublicStockSerializer(serializers.Serializer):
    ingredient_id = serializers.UUIDField()
    name = serializers.CharField()
    base_unit = serializers.CharField()
    on_hand = serializers.CharField()
    reorder_point = serializers.CharField()
    below_reorder = serializers.BooleanField()


def delivery_row(d: Any) -> dict[str, Any]:
    return {
        "id": d.id,
        "endpoint_id": d.endpoint_id,
        "event_id": d.event_id,
        "event_type": d.event_type,
        "status": d.status,
        "attempts": d.attempts,
        "next_attempt_at": d.next_attempt_at,
        "last_status_code": d.last_status_code,
        "last_error": d.last_error,
        "delivered_at": d.delivered_at,
        "created_at": d.created_at,
    }
