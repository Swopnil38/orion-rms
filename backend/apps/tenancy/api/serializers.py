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
