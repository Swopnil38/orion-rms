from __future__ import annotations

from rest_framework import serializers

from apps.menu import selectors as menu

ROUTE_CHOICES = menu.station_keys()


class StationSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(max_length=40)
    routes = serializers.ListField(
        child=serializers.ChoiceField(choices=ROUTE_CHOICES), required=False, default=list
    )
    is_expo = serializers.BooleanField(default=False)
    sort_order = serializers.IntegerField(min_value=0, default=0)
    amber_after = serializers.IntegerField(min_value=1, default=300)
    orange_after = serializers.IntegerField(min_value=1, default=600)
    red_after = serializers.IntegerField(min_value=1, default=900)


class TicketItemSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    order_item_id = serializers.UUIDField()
    name = serializers.CharField()
    quantity = serializers.IntegerField()
    seat = serializers.IntegerField()
    course = serializers.CharField()
    modifiers = serializers.ListField(child=serializers.CharField())
    notes = serializers.CharField()
    allergy = serializers.CharField()
    allergy_acknowledged = serializers.SerializerMethodField()
    status = serializers.CharField()
    ready = serializers.SerializerMethodField()

    def get_allergy_acknowledged(self, obj: object) -> bool:
        return getattr(obj, "allergy_acknowledged_at", None) is not None

    def get_ready(self, obj: object) -> bool:
        """For expo: a station has bumped this item."""
        return getattr(obj, "order_item_id", None) in self.context.get("ready", set())


class TicketSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    station_id = serializers.UUIDField()
    check_id = serializers.UUIDField(source="check_ref_id")
    check_number = serializers.IntegerField()
    mode = serializers.CharField()
    table_label = serializers.CharField()
    server_name = serializers.CharField()
    status = serializers.CharField()
    fired_at = serializers.DateTimeField()
    done_at = serializers.DateTimeField(allow_null=True)
    recalled_at = serializers.DateTimeField(allow_null=True)
    age_seconds = serializers.SerializerMethodField()
    aging = serializers.SerializerMethodField()
    version = serializers.IntegerField()
    items = TicketItemSerializer(many=True)

    def get_age_seconds(self, obj: object) -> int:
        now = self.context["now"]
        end = getattr(obj, "done_at", None) or now
        return int((end - obj.fired_at).total_seconds())  # type: ignore[attr-defined]

    def get_aging(self, obj: object) -> str:
        return str(self.context["aging"](obj))


class BoardSerializer(serializers.Serializer):
    station = StationSerializer()
    server_time = serializers.DateTimeField()
    tickets = TicketSerializer(many=True)


class AllDaySerializer(serializers.Serializer):
    name = serializers.CharField()
    quantity = serializers.IntegerField()


class CounterLineSerializer(serializers.Serializer):
    name = serializers.CharField()
    quantity = serializers.IntegerField()


class CounterOrderSerializer(serializers.Serializer):
    check_id = serializers.UUIDField()
    number = serializers.IntegerField()
    fired_at = serializers.DateTimeField()
    ready_at = serializers.DateTimeField(allow_null=True)
    items = CounterLineSerializer(many=True)


class CounterOrdersSerializer(serializers.Serializer):
    server_time = serializers.DateTimeField()
    preparing = CounterOrderSerializer(many=True)
    ready = CounterOrderSerializer(many=True)
