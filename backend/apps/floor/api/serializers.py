from typing import Any

from rest_framework import serializers

from ..models import ReservationStatus, SeatingStatus, TableShape, WaitlistStatus, Zone


class FloorPlanSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(max_length=80)
    sort_order = serializers.IntegerField(min_value=0, required=False, default=0)


class SectionSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(max_length=80)
    color_index = serializers.IntegerField(min_value=0, max_value=11, required=False, default=0)


class TableSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    floor_plan_id = serializers.UUIDField(read_only=True)
    section_id = serializers.UUIDField(required=False, allow_null=True)
    name = serializers.CharField(max_length=16)
    shape = serializers.ChoiceField(choices=TableShape.choices, required=False)
    zone = serializers.ChoiceField(choices=Zone.choices, required=False)
    seats_min = serializers.IntegerField(min_value=1, max_value=40, required=False)
    seats_max = serializers.IntegerField(min_value=1, max_value=40, required=False)
    x = serializers.IntegerField(min_value=0, max_value=4000, required=False)
    y = serializers.IntegerField(min_value=0, max_value=4000, required=False)
    width = serializers.IntegerField(min_value=20, max_value=800, required=False)
    height = serializers.IntegerField(min_value=20, max_value=800, required=False)
    rotation = serializers.IntegerField(min_value=-359, max_value=359, required=False)
    combinable = serializers.BooleanField(required=False)
    reservable = serializers.BooleanField(required=False)


class LayoutWriteSerializer(serializers.Serializer):
    tables = TableSerializer(many=True)


class SeatingSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    table_ids = serializers.SerializerMethodField()
    covers = serializers.IntegerField()
    status = serializers.ChoiceField(choices=SeatingStatus.choices)
    seated_at = serializers.DateTimeField()
    guest_id = serializers.UUIDField(allow_null=True)
    guest_name = serializers.SerializerMethodField()
    reservation_id = serializers.UUIDField(allow_null=True)
    server_id = serializers.IntegerField(allow_null=True)
    server_name = serializers.SerializerMethodField()
    notes = serializers.CharField()

    def get_table_ids(self, obj: Any) -> list[str]:
        return [str(t.id) for t in obj.tables.all()]

    def get_guest_name(self, obj: Any) -> str:
        return obj.guest.display_name if obj.guest else ""

    def get_server_name(self, obj: Any) -> str:
        return obj.server.full_name if obj.server else ""


class UpcomingSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    starts_at = serializers.DateTimeField()
    party_size = serializers.IntegerField()
    guest_name = serializers.CharField(source="guest.display_name")


class TableStateSerializer(serializers.Serializer):
    table = TableSerializer()
    section_name = serializers.SerializerMethodField()
    state = serializers.CharField()
    seating = SeatingSerializer(allow_null=True)
    upcoming = UpcomingSerializer(allow_null=True)

    def get_section_name(self, obj: Any) -> str:
        return obj.table.section.name if obj.table.section else ""


class FloorSerializer(serializers.Serializer):
    plans = FloorPlanSerializer(many=True)
    sections = SectionSerializer(many=True)
    tables = TableStateSerializer(many=True)


class SeatWriteSerializer(serializers.Serializer):
    table_ids = serializers.ListField(child=serializers.UUIDField(), min_length=1)
    covers = serializers.IntegerField(min_value=1, max_value=200)
    reservation_id = serializers.UUIDField(required=False, allow_null=True)
    waitlist_entry_id = serializers.UUIDField(required=False, allow_null=True)
    guest_id = serializers.UUIDField(required=False, allow_null=True)
    server_id = serializers.IntegerField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True)


class SeatingUpdateSerializer(serializers.Serializer):
    table_ids = serializers.ListField(child=serializers.UUIDField(), required=False)
    server_id = serializers.IntegerField(required=False, allow_null=True)
    merge_seating_id = serializers.UUIDField(required=False)


class ReservationSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    guest_id = serializers.UUIDField()
    guest_name = serializers.CharField(source="guest.display_name")
    guest_phone = serializers.CharField(source="guest.phone")
    guest_notes = serializers.CharField(source="guest.notes")
    guest_allergies = serializers.ListField(source="guest.allergies", child=serializers.CharField())
    guest_visit_count = serializers.IntegerField(source="guest.visit_count")
    guest_no_show_count = serializers.IntegerField(source="guest.no_show_count")
    party_size = serializers.IntegerField()
    starts_at = serializers.DateTimeField()
    duration_minutes = serializers.IntegerField()
    status = serializers.ChoiceField(choices=ReservationStatus.choices)
    notes = serializers.CharField()
    occasion = serializers.CharField()
    tags = serializers.ListField(child=serializers.CharField())
    source = serializers.CharField()  # type: ignore[assignment]
    is_late = serializers.BooleanField()
    arrived_at = serializers.DateTimeField(allow_null=True)
    table_ids = serializers.SerializerMethodField()

    def get_table_ids(self, obj: Any) -> list[str]:
        return [str(h.table_id) for h in obj.holds.all() if h.active]


class ReservationWriteSerializer(serializers.Serializer):
    guest_id = serializers.UUIDField(required=False, allow_null=True)
    guest_name = serializers.CharField(max_length=160, required=False, allow_blank=True)
    guest_phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    guest_email = serializers.EmailField(required=False, allow_blank=True)
    party_size = serializers.IntegerField(min_value=1, max_value=200)
    starts_at = serializers.DateTimeField()
    duration_minutes = serializers.IntegerField(
        min_value=15, max_value=600, required=False, allow_null=True
    )
    notes = serializers.CharField(required=False, allow_blank=True)
    occasion = serializers.CharField(max_length=40, required=False, allow_blank=True)
    tags = serializers.ListField(child=serializers.CharField(max_length=40), required=False)
    table_ids = serializers.ListField(child=serializers.UUIDField(), required=False)


class ReservationUpdateSerializer(serializers.Serializer):
    party_size = serializers.IntegerField(min_value=1, max_value=200, required=False)
    starts_at = serializers.DateTimeField(required=False)
    duration_minutes = serializers.IntegerField(min_value=15, max_value=600, required=False)
    notes = serializers.CharField(required=False, allow_blank=True)
    occasion = serializers.CharField(max_length=40, required=False, allow_blank=True)
    tags = serializers.ListField(child=serializers.CharField(max_length=40), required=False)
    table_ids = serializers.ListField(child=serializers.UUIDField(), required=False)


class ReservationActionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["confirm", "arrive", "cancel", "no_show"])
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True)


class ReservationSettingsSerializer(serializers.Serializer):
    max_covers_per_slot = serializers.IntegerField(min_value=0, max_value=1000)
    durations = serializers.DictField(child=serializers.IntegerField(min_value=15, max_value=600))
    default_duration_minutes = serializers.IntegerField(min_value=15, max_value=600)
    reminder_hours = serializers.IntegerField(min_value=1, max_value=72)
    late_after_minutes = serializers.IntegerField(min_value=0, max_value=120)
    upcoming_window_minutes = serializers.IntegerField(min_value=0, max_value=240)


class AvailabilitySerializer(serializers.Serializer):
    tables = TableSerializer(many=True)


class WaitlistEntrySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    guest_id = serializers.UUIDField(allow_null=True)
    name = serializers.CharField()
    phone = serializers.CharField()
    party_size = serializers.IntegerField()
    quoted_minutes = serializers.IntegerField()
    status = serializers.ChoiceField(choices=WaitlistStatus.choices)
    notes = serializers.CharField()
    created_at = serializers.DateTimeField()
    notified_at = serializers.DateTimeField(allow_null=True)
    seated_at = serializers.DateTimeField(allow_null=True)
    actual_wait_minutes = serializers.IntegerField(allow_null=True)


class WaitlistWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    party_size = serializers.IntegerField(min_value=1, max_value=100)
    quoted_minutes = serializers.IntegerField(min_value=0, max_value=300)
    notes = serializers.CharField(max_length=200, required=False, allow_blank=True)


class WaitlistActionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["notify", "cancel", "left"])
