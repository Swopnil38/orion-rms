from __future__ import annotations

from rest_framework import serializers

from apps.core.api.base import MoneyField

from ..models import CheckMode, DiscountKind, ReasonKind

# --- Output --------------------------------------------------------------------------------------


class ModifierOutSerializer(serializers.Serializer):
    option_id = serializers.UUIDField()
    group_id = serializers.UUIDField()
    name = serializers.CharField()
    price_delta = serializers.IntegerField()
    parent = serializers.UUIDField(allow_null=True)  # type: ignore[assignment]


class OrderItemSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    item_id = serializers.UUIDField()
    name = serializers.CharField()
    seat = serializers.IntegerField()
    quantity = serializers.IntegerField()
    course = serializers.CharField()
    station = serializers.CharField()
    status = serializers.CharField()
    unit_price = MoneyField()
    modifiers = ModifierOutSerializer(many=True)
    modifiers_total = MoneyField()
    notes = serializers.CharField()
    allergy = serializers.CharField()
    line_subtotal = MoneyField()
    line_discount = MoneyField()
    line_service_charge = MoneyField()
    line_tax = MoneyField()
    line_total = MoneyField()
    is_comp = serializers.BooleanField()
    fire_at = serializers.DateTimeField(allow_null=True)
    sent_at = serializers.DateTimeField(allow_null=True)
    made_at = serializers.DateTimeField(allow_null=True)
    voided_at = serializers.DateTimeField(allow_null=True)
    void_reason = serializers.CharField()


class AppliedDiscountSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    order_item_id = serializers.UUIDField(allow_null=True)
    name = serializers.CharField()
    kind = serializers.CharField()
    value = serializers.IntegerField()
    is_comp = serializers.BooleanField()
    reason = serializers.CharField()
    amount = MoneyField()


class CheckSummarySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    number = serializers.IntegerField()
    business_day = serializers.DateField()
    mode = serializers.CharField()
    status = serializers.CharField()
    seating_id = serializers.UUIDField(allow_null=True)
    table_label = serializers.CharField()
    server_id = serializers.IntegerField()
    server_name = serializers.CharField(source="server.full_name")
    guest_id = serializers.UUIDField(allow_null=True)
    covers = serializers.IntegerField()
    opened_at = serializers.DateTimeField()
    printed_at = serializers.DateTimeField(allow_null=True)
    closed_at = serializers.DateTimeField(allow_null=True)
    total = MoneyField()
    paid_total = MoneyField()
    balance_due = MoneyField()
    version = serializers.IntegerField()


class CheckSerializer(CheckSummarySerializer):
    notes = serializers.CharField()
    prices_include_tax = serializers.BooleanField()
    subtotal = MoneyField()
    discount_total = MoneyField()
    service_charge_total = MoneyField()
    tax_total = MoneyField()
    tip_total = MoneyField()
    items = OrderItemSerializer(many=True)
    discounts = AppliedDiscountSerializer(many=True)


class DiscountSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(max_length=80)
    kind = serializers.ChoiceField(choices=DiscountKind.choices)
    value = serializers.IntegerField(min_value=1)
    applies_to = serializers.ChoiceField(choices=["check", "item"], default="check")
    requires_approval = serializers.BooleanField(default=False)
    is_active = serializers.BooleanField(default=True)


class ReasonCodeSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    kind = serializers.ChoiceField(choices=ReasonKind.choices)
    label = serializers.CharField(max_length=80)  # type: ignore[assignment]
    is_active = serializers.BooleanField(default=True)


class OrderSettingsSerializer(serializers.Serializer):
    auto_gratuity_party_size = serializers.IntegerField(min_value=0, max_value=100)
    auto_gratuity_bp = serializers.IntegerField(min_value=0, max_value=10_000)
    service_charge_taxable = serializers.BooleanField()
    discount_limit_without_approval_bp = serializers.IntegerField(min_value=0, max_value=10_000)
    tip_presets_bp = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=10_000), max_length=6
    )


# --- Input ---------------------------------------------------------------------------------------


class CheckOpenSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False, help_text="Client-generated UUIDv7 (offline).")
    mode = serializers.ChoiceField(choices=CheckMode.choices, default=CheckMode.TABLE)
    seating_id = serializers.UUIDField(required=False, allow_null=True)
    table_label = serializers.CharField(max_length=60, required=False, allow_blank=True)
    covers = serializers.IntegerField(min_value=1, max_value=500, default=1)
    guest_id = serializers.UUIDField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=1000)


class CheckUpdateSerializer(serializers.Serializer):
    covers = serializers.IntegerField(min_value=1, max_value=500)
    table_label = serializers.CharField(max_length=60, allow_blank=True)
    guest_id = serializers.UUIDField(allow_null=True)
    notes = serializers.CharField(allow_blank=True, max_length=1000)


class ModifierPickSerializer(serializers.Serializer):
    option_id = serializers.UUIDField()
    children = serializers.ListField(child=serializers.DictField(), required=False)


class ItemInSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False, help_text="Client-generated UUIDv7 (offline).")
    item_id = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=1, max_value=999, default=1)
    seat = serializers.IntegerField(min_value=0, max_value=99, default=0)
    course = serializers.CharField(max_length=16, required=False, allow_blank=True)
    modifiers = ModifierPickSerializer(many=True, required=False)
    notes = serializers.CharField(max_length=200, required=False, allow_blank=True)
    allergy = serializers.CharField(max_length=200, required=False, allow_blank=True)


class ItemsAddSerializer(serializers.Serializer):
    items = ItemInSerializer(many=True)
    send = serializers.BooleanField(default=False)


class ItemUpdateSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1, max_value=999)
    seat = serializers.IntegerField(min_value=0, max_value=99)
    course = serializers.CharField(max_length=16)
    modifiers = ModifierPickSerializer(many=True)
    notes = serializers.CharField(max_length=200, allow_blank=True)
    allergy = serializers.CharField(max_length=200, allow_blank=True)


class ApprovalMixin(serializers.Serializer):
    approval_token = serializers.CharField(required=False, allow_blank=True, max_length=200)


class VoidItemSerializer(ApprovalMixin):
    reason = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    was_made = serializers.BooleanField(required=False, allow_null=True, default=None)


class SendSerializer(serializers.Serializer):
    item_ids = serializers.ListField(child=serializers.UUIDField(), required=False)


class CourseActionSerializer(serializers.Serializer):
    course = serializers.CharField(max_length=16)
    action = serializers.ChoiceField(choices=["hold", "fire"])
    fire_at = serializers.DateTimeField(required=False, allow_null=True)


class DiscountApplySerializer(ApprovalMixin):
    discount_id = serializers.UUIDField(required=False)
    kind = serializers.ChoiceField(choices=DiscountKind.choices, required=False)
    value = serializers.IntegerField(min_value=1, required=False)
    name = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    item_id = serializers.UUIDField(required=False)
    comp = serializers.BooleanField(default=False)
    reason = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")


class TransferSerializer(serializers.Serializer):
    target_check_id = serializers.UUIDField()
    item_ids = serializers.ListField(child=serializers.UUIDField(), min_length=1)


class MergeSerializer(serializers.Serializer):
    other_check_id = serializers.UUIDField()


class ServerSerializer(serializers.Serializer):
    server_id = serializers.IntegerField()


class CheckActionSerializer(ApprovalMixin):
    action = serializers.ChoiceField(choices=["print", "close", "reopen", "void"])
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
