from typing import Any

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.core.api.base import MoneyField

from .. import services
from ..models import DeliveryStatus, JobKind, JobStatus, Provider

CredentialsField = serializers.DictField(
    child=serializers.CharField(allow_blank=True, max_length=500),
    write_only=True,
    required=False,
)


class PartnerConnectionSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    provider = serializers.ChoiceField(choices=Provider.choices, read_only=True)
    store_id = serializers.CharField(read_only=True)
    enabled = serializers.BooleanField(read_only=True)
    auto_accept = serializers.BooleanField(read_only=True)
    options = serializers.DictField(read_only=True)
    has_credentials = serializers.SerializerMethodField()
    webhook_path = serializers.SerializerMethodField()
    last_menu_sync_at = serializers.DateTimeField(read_only=True, allow_null=True)
    last_feed_at = serializers.DateTimeField(read_only=True, allow_null=True)

    def get_has_credentials(self, obj: Any) -> bool:
        return services.has_credentials(obj)

    def get_webhook_path(self, obj: Any) -> str:
        """Where the provider is told to send requests (signed with the webhook secret)."""
        if obj.provider == Provider.GOOGLE_RESERVE:
            return f"/api/v1/partners/google-reserve/{obj.store_id}/"
        return f"/api/v1/webhooks/delivery/{obj.provider}/{obj.store_id}"


class ConnectionCreateSerializer(serializers.Serializer):
    provider = serializers.ChoiceField(choices=Provider.choices)
    store_id = serializers.CharField(max_length=80)
    credentials = CredentialsField
    enabled = serializers.BooleanField(required=False, default=False)
    auto_accept = serializers.BooleanField(required=False, default=False)
    options = serializers.DictField(required=False, default=dict)


class ConnectionUpdateSerializer(serializers.Serializer):
    store_id = serializers.CharField(max_length=80, required=False)
    credentials = CredentialsField
    enabled = serializers.BooleanField(required=False)
    auto_accept = serializers.BooleanField(required=False)
    options = serializers.DictField(required=False)


class MappingSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    connection_id = serializers.UUIDField(read_only=True)
    provider = serializers.CharField(source="connection.provider", read_only=True)
    kind = serializers.CharField(read_only=True)
    external_id = serializers.CharField(read_only=True)
    external_name = serializers.CharField(read_only=True)
    item_id = serializers.UUIDField(read_only=True, allow_null=True)
    item_name = serializers.CharField(source="item.name", read_only=True, default=None)
    option_id = serializers.UUIDField(read_only=True, allow_null=True)
    option_name = serializers.CharField(source="option.name", read_only=True, default=None)
    is_mapped = serializers.SerializerMethodField()

    def get_is_mapped(self, obj: Any) -> bool:
        return obj.item_id is not None or obj.option_id is not None


class MappingWriteSerializer(serializers.Serializer):
    item_id = serializers.UUIDField(required=False, allow_null=True)
    option_id = serializers.UUIDField(required=False, allow_null=True)


class DeliveryModifierSerializer(serializers.Serializer):
    external_id = serializers.CharField()
    name = serializers.CharField()
    quantity = serializers.IntegerField()


class DeliveryLineSerializer(serializers.Serializer):
    external_id = serializers.CharField()
    name = serializers.CharField()
    quantity = serializers.IntegerField()
    notes = serializers.CharField()
    modifiers = DeliveryModifierSerializer(many=True)


class DeliveryOrderSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    connection_id = serializers.UUIDField(read_only=True)
    provider = serializers.CharField(source="connection.provider", read_only=True)
    external_id = serializers.CharField(read_only=True)
    display_id = serializers.CharField(read_only=True)
    status = serializers.ChoiceField(choices=DeliveryStatus.choices, read_only=True)
    customer_name = serializers.CharField(read_only=True)
    provider_total = MoneyField(read_only=True)
    check_id = serializers.UUIDField(source="check_ref_id", read_only=True, allow_null=True)
    check_number = serializers.IntegerField(source="check_ref.number", read_only=True, default=None)
    check_total = serializers.SerializerMethodField()
    problem = serializers.CharField(read_only=True)
    lines = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(read_only=True)
    accepted_at = serializers.DateTimeField(read_only=True, allow_null=True)

    @extend_schema_field(MoneyField())
    def get_check_total(self, obj: Any) -> dict[str, Any] | None:
        total = services.check_total(obj)
        if total is None:
            return None
        return {"amount": total, "currency": self.context.get("currency", "USD")}

    @extend_schema_field(DeliveryLineSerializer(many=True))
    def get_lines(self, obj: Any) -> list[dict[str, Any]]:
        return list(obj.payload.get("lines", []))


class DeliveryActionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["accept", "reject", "ready", "picked_up"])
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class JobSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    connection_id = serializers.UUIDField(read_only=True)
    provider = serializers.CharField(source="connection.provider", read_only=True)
    kind = serializers.ChoiceField(choices=JobKind.choices, read_only=True)
    status = serializers.ChoiceField(choices=JobStatus.choices, read_only=True)
    attempts = serializers.IntegerField(read_only=True)
    next_attempt_at = serializers.DateTimeField(read_only=True)
    last_error = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class GoogleBookingSerializer(serializers.Serializer):
    booking_id = serializers.CharField(read_only=True)
    reservation_id = serializers.UUIDField(read_only=True)
    status = serializers.CharField(source="reservation.status", read_only=True)
    starts_at = serializers.DateTimeField(source="reservation.starts_at", read_only=True)
    party_size = serializers.IntegerField(source="reservation.party_size", read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


# --- Public, signed partner payloads --------------------------------------------------------------


class GoogleAvailabilityRequestSerializer(serializers.Serializer):
    date = serializers.DateField()
    party_size = serializers.IntegerField(min_value=1, max_value=100)


class GoogleUserSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True, default="")
    email = serializers.EmailField(required=False, allow_blank=True, default="")


class GoogleBookingCreateSerializer(serializers.Serializer):
    idempotency_token = serializers.CharField(min_length=8, max_length=128)
    starts_at = serializers.DateTimeField()
    party_size = serializers.IntegerField(min_value=1, max_value=100)
    user = GoogleUserSerializer()
    notes = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class GoogleBookingUpdateSerializer(serializers.Serializer):
    starts_at = serializers.DateTimeField(required=False)
    party_size = serializers.IntegerField(min_value=1, max_value=100, required=False)
