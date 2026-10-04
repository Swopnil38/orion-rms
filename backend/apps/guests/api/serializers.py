from rest_framework import serializers


class GuestSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    display_name = serializers.CharField()
    phone = serializers.CharField()
    email = serializers.CharField()
    notes = serializers.CharField()
    allergies = serializers.ListField(child=serializers.CharField())
    tags = serializers.ListField(child=serializers.CharField())
    visit_count = serializers.IntegerField()
    no_show_count = serializers.IntegerField()
    last_visit_at = serializers.DateTimeField(allow_null=True)
    marketing_consent = serializers.BooleanField()


class GuestVisitSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    location_name = serializers.CharField(source="location.name")
    source = serializers.CharField()  # type: ignore[assignment]
    visited_at = serializers.DateTimeField()
    covers = serializers.IntegerField()


class GuestDetailSerializer(GuestSerializer):
    visits = GuestVisitSerializer(many=True)


class GuestWriteSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=80, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=80, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    allergies = serializers.ListField(child=serializers.CharField(max_length=40), required=False)
    tags = serializers.ListField(child=serializers.CharField(max_length=40), required=False)
    marketing_consent = serializers.BooleanField(required=False)


class AnonymizeSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True)


class GuestExportSerializer(serializers.Serializer):
    guest = serializers.DictField()
    visits = serializers.ListField(child=serializers.DictField())
