from rest_framework import serializers

from apps.core.api.base import MoneyField


class DisplayLineSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    quantity = serializers.IntegerField()
    modifiers = serializers.ListField(child=serializers.CharField())
    line_total = MoneyField()


class DisplayLoyaltySerializer(serializers.Serializer):
    first_name = serializers.CharField()
    points_earned = serializers.IntegerField()
    balance = serializers.IntegerField()
    tier = serializers.CharField()


class DisplaySerializer(serializers.Serializer):
    state = serializers.ChoiceField(choices=["idle", "order", "thanks"])
    server_time = serializers.DateTimeField()
    check_id = serializers.UUIDField(allow_null=True)
    number = serializers.IntegerField(allow_null=True)
    mode = serializers.CharField()
    version = serializers.IntegerField()
    lines = DisplayLineSerializer(many=True)
    subtotal = MoneyField()
    discount_total = MoneyField()
    service_charge_total = MoneyField()
    tax_total = MoneyField()
    total = MoneyField()
    paid_total = MoneyField()
    balance_due = MoneyField()
    thanks_until = serializers.DateTimeField(allow_null=True)
    loyalty = DisplayLoyaltySerializer(allow_null=True)
    loyalty_invite = serializers.BooleanField()


class PresentSerializer(serializers.Serializer):
    check_id = serializers.UUIDField(allow_null=True)
