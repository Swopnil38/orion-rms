from rest_framework import serializers

from ..models import DeviceKind


class LocationSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    slug = serializers.CharField()
    organization_id = serializers.UUIDField()
    organization_name = serializers.CharField(source="organization.name")
    brand_id = serializers.UUIDField()
    brand_name = serializers.CharField(source="brand.name")
    timezone = serializers.CharField()
    currency = serializers.CharField()
    locale = serializers.CharField()
    business_day_cutoff = serializers.TimeField()
    prices_include_tax = serializers.BooleanField()
    is_commissary = serializers.BooleanField()
    address = serializers.CharField()
    phone = serializers.CharField()


class LocationUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200, required=False)
    timezone = serializers.CharField(max_length=64, required=False)
    currency = serializers.CharField(max_length=3, required=False)
    locale = serializers.CharField(max_length=16, required=False)
    business_day_cutoff = serializers.TimeField(required=False)
    prices_include_tax = serializers.BooleanField(required=False)
    address = serializers.CharField(required=False, allow_blank=True)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True)


class DeviceSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    kind = serializers.ChoiceField(choices=DeviceKind.choices)
    location_id = serializers.UUIDField()
    last_seen_at = serializers.DateTimeField(allow_null=True)
    revoked_at = serializers.DateTimeField(allow_null=True)
    created_at = serializers.DateTimeField()


class CurrentDeviceSerializer(DeviceSerializer):
    location = LocationSerializer()


class DeviceCodeIssueSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=DeviceKind.choices)


class DeviceCodeSerializer(serializers.Serializer):
    code = serializers.CharField()
    kind = serializers.ChoiceField(choices=DeviceKind.choices)
    expires_at = serializers.DateTimeField()


class DeviceRegisterSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=16)
    name = serializers.CharField(max_length=120)
