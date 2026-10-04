from decimal import Decimal
from typing import Any

from rest_framework import serializers

from apps.core.api.base import MoneyField

from ..models import (
    BaseUnit,
    CountStatus,
    IngredientCategory,
    MovementKind,
    POStatus,
    TransferStatus,
    WasteReason,
)


def qty(**kwargs: Any) -> serializers.DecimalField:
    return serializers.DecimalField(max_digits=14, decimal_places=4, **kwargs)


def cost(**kwargs: Any) -> serializers.DecimalField:
    return serializers.DecimalField(max_digits=18, decimal_places=6, **kwargs)


class ZoneSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(max_length=80)
    sort_order = serializers.IntegerField(min_value=0, required=False, default=0)


class SupplierSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    contact_name = serializers.CharField()
    email = serializers.CharField()
    phone = serializers.CharField()
    lead_time_days = serializers.IntegerField()
    minimum_order = MoneyField()
    order_days = serializers.ListField(child=serializers.IntegerField())
    notes = serializers.CharField()


class SupplierWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    contact_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    lead_time_days = serializers.IntegerField(min_value=0, max_value=60, required=False)
    minimum_order = MoneyField(required=False)
    order_days = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=6), required=False
    )
    notes = serializers.CharField(required=False, allow_blank=True)


class PurchaseUnitSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    name = serializers.CharField(max_length=80)
    base_quantity = qty()
    supplier_id = serializers.UUIDField(required=False, allow_null=True)


class IngredientStockSerializer(serializers.Serializer):
    storage_zone_id = serializers.UUIDField(allow_null=True)
    par_level = qty()
    reorder_point = qty()
    on_hand = qty()
    avg_unit_cost = cost()
    last_unit_cost = cost()


class IngredientSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    category = serializers.ChoiceField(choices=IngredientCategory.choices)
    base_unit = serializers.ChoiceField(choices=BaseUnit.choices)
    allergens = serializers.ListField(child=serializers.CharField())
    is_prep = serializers.BooleanField()
    shelf_life_days = serializers.IntegerField(allow_null=True)
    preferred_supplier_id = serializers.UUIDField(allow_null=True)
    purchase_units = PurchaseUnitSerializer(many=True)
    stock = IngredientStockSerializer(allow_null=True)
    below_reorder = serializers.BooleanField()


class IngredientWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    category = serializers.ChoiceField(choices=IngredientCategory.choices, required=False)
    base_unit = serializers.ChoiceField(choices=BaseUnit.choices)
    allergens = serializers.ListField(child=serializers.CharField(max_length=16), required=False)
    is_prep = serializers.BooleanField(required=False)
    shelf_life_days = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    preferred_supplier_id = serializers.UUIDField(required=False, allow_null=True)
    purchase_units = PurchaseUnitSerializer(many=True, required=False)


class StockSettingsWriteSerializer(serializers.Serializer):
    storage_zone_id = serializers.UUIDField(required=False, allow_null=True)
    par_level = qty(required=False, min_value=0)
    reorder_point = qty(required=False, min_value=0)


class MovementSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=MovementKind.choices)
    quantity = qty()
    unit_cost = cost()
    reason = serializers.CharField()
    source_type = serializers.CharField()
    created_at = serializers.DateTimeField()


class IngredientDetailSerializer(IngredientSerializer):
    movements = MovementSerializer(many=True)
    cost_history = MovementSerializer(many=True)


class RecipeLineSerializer(serializers.Serializer):
    ingredient_id = serializers.UUIDField()
    quantity = qty(min_value=0)
    yield_factor = serializers.DecimalField(
        max_digits=5, decimal_places=4, required=False, default=Decimal(1)
    )


class CostLineSerializer(serializers.Serializer):
    ingredient_id = serializers.UUIDField()
    ingredient_name = serializers.CharField()
    quantity = qty()
    yield_factor = serializers.DecimalField(max_digits=5, decimal_places=4)
    unit_cost = cost()
    cost = MoneyField()


class RecipeSerializer(serializers.Serializer):
    yield_quantity = qty()
    lines = CostLineSerializer(many=True)
    plate_cost = MoneyField()


class RecipeWriteSerializer(serializers.Serializer):
    yield_quantity = qty(required=False, default=Decimal(1))
    lines = RecipeLineSerializer(many=True)


class AdjustmentSerializer(serializers.Serializer):
    ingredient_id = serializers.UUIDField()
    quantity = qty()


class AdjustmentListSerializer(serializers.Serializer):
    adjustments = AdjustmentSerializer(many=True)


class PlateCostSerializer(serializers.Serializer):
    item_id = serializers.UUIDField()
    plate_cost = MoneyField()


class POLineWriteSerializer(serializers.Serializer):
    ingredient_id = serializers.UUIDField()
    purchase_unit_id = serializers.UUIDField(required=False, allow_null=True)
    quantity = qty()
    unit_price = MoneyField()


class POWriteSerializer(serializers.Serializer):
    supplier_id = serializers.UUIDField()
    expected_on = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    lines = POLineWriteSerializer(many=True)


class POUpdateSerializer(serializers.Serializer):
    expected_on = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    lines = POLineWriteSerializer(many=True, required=False)


class POLineSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    ingredient_id = serializers.UUIDField()
    ingredient_name = serializers.CharField(source="ingredient.name")
    purchase_unit_id = serializers.UUIDField(allow_null=True)
    unit_name = serializers.SerializerMethodField()
    quantity = qty()
    unit_price = MoneyField()
    received_quantity = qty()

    def get_unit_name(self, line: Any) -> str:
        return line.purchase_unit.name if line.purchase_unit else line.ingredient.base_unit


class POSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    number = serializers.IntegerField()
    supplier_id = serializers.UUIDField()
    supplier_name = serializers.CharField(source="supplier.name")
    status = serializers.ChoiceField(choices=POStatus.choices)
    expected_on = serializers.DateField(allow_null=True)
    notes = serializers.CharField()
    sent_at = serializers.DateTimeField(allow_null=True)
    source = serializers.CharField()  # type: ignore[assignment]
    created_at = serializers.DateTimeField()
    lines = POLineSerializer(many=True)


class ReceiptLineWriteSerializer(serializers.Serializer):
    order_line_id = serializers.UUIDField(required=False, allow_null=True)
    ingredient_id = serializers.UUIDField()
    purchase_unit_id = serializers.UUIDField(required=False, allow_null=True)
    quantity = qty()
    unit_price = MoneyField()


class ReceiptWriteSerializer(serializers.Serializer):
    order_id = serializers.UUIDField(required=False, allow_null=True)
    supplier_id = serializers.UUIDField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    lines = ReceiptLineWriteSerializer(many=True)


class ReceiptSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    order_id = serializers.UUIDField(allow_null=True)
    created_at = serializers.DateTimeField()


class CountSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    storage_zone_id = serializers.UUIDField(allow_null=True)
    status = serializers.ChoiceField(choices=CountStatus.choices)
    created_at = serializers.DateTimeField()
    submitted_at = serializers.DateTimeField(allow_null=True)
    approved_at = serializers.DateTimeField(allow_null=True)


class VarianceLineSerializer(serializers.Serializer):
    ingredient_id = serializers.UUIDField()
    ingredient_name = serializers.CharField()
    base_unit = serializers.CharField()
    expected = qty()
    counted = qty()
    variance = qty()
    variance_value = MoneyField()


class CountDetailSerializer(CountSerializer):
    lines = VarianceLineSerializer(many=True)


class CountStartSerializer(serializers.Serializer):
    storage_zone_id = serializers.UUIDField(required=False, allow_null=True)


class CountLineWriteSerializer(serializers.Serializer):
    ingredient_id = serializers.UUIDField()
    counted_quantity = qty(min_value=0)


class CountLinesWriteSerializer(serializers.Serializer):
    lines = CountLineWriteSerializer(many=True)


class WasteWriteSerializer(serializers.Serializer):
    ingredient_id = serializers.UUIDField(required=False, allow_null=True)
    item_id = serializers.UUIDField(required=False, allow_null=True)
    quantity = qty()
    reason = serializers.ChoiceField(choices=WasteReason.choices)
    note = serializers.CharField(max_length=200, required=False, allow_blank=True)


class WasteSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    ingredient_id = serializers.UUIDField(allow_null=True)
    item_id = serializers.UUIDField(allow_null=True)
    name = serializers.SerializerMethodField()
    quantity = qty()
    reason = serializers.ChoiceField(choices=WasteReason.choices)
    cost = MoneyField()
    note = serializers.CharField()
    created_at = serializers.DateTimeField()

    def get_name(self, entry: Any) -> str:
        return entry.ingredient.name if entry.ingredient_id else entry.item.name


class PrepTaskSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    business_day = serializers.DateField()
    ingredient_id = serializers.UUIDField()
    ingredient_name = serializers.CharField(source="ingredient.name")
    base_unit = serializers.CharField(source="ingredient.base_unit")
    quantity = qty()
    note = serializers.CharField()
    source = serializers.CharField()  # type: ignore[assignment]
    done_at = serializers.DateTimeField(allow_null=True)


class PrepTaskWriteSerializer(serializers.Serializer):
    business_day = serializers.DateField()
    ingredient_id = serializers.UUIDField()
    quantity = qty()
    note = serializers.CharField(max_length=200, required=False, allow_blank=True)


class PrepTaskDoneSerializer(serializers.Serializer):
    done = serializers.BooleanField()


class PrepBatchWriteSerializer(serializers.Serializer):
    ingredient_id = serializers.UUIDField()
    quantity = qty()
    task_id = serializers.UUIDField(required=False, allow_null=True)


class PrepBatchSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    ingredient_id = serializers.UUIDField()
    quantity = qty()
    unit_cost = cost()
    expires_at = serializers.DateTimeField(allow_null=True)


# --- Transfers (INV-07) --------------------------------------------------------------------------


class TransferLineWriteSerializer(serializers.Serializer):
    ingredient_id = serializers.UUIDField()
    quantity = qty()  # base units


class TransferWriteSerializer(serializers.Serializer):
    to_location_id = serializers.UUIDField()
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = TransferLineWriteSerializer(many=True)


class TransferUpdateSerializer(serializers.Serializer):
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = TransferLineWriteSerializer(many=True, required=False)


class TransferReceiveLineSerializer(serializers.Serializer):
    line_id = serializers.UUIDField()
    received_quantity = qty()


class TransferReceiveSerializer(serializers.Serializer):
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = TransferReceiveLineSerializer(many=True)


class TransferLineSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    ingredient_id = serializers.UUIDField()
    ingredient_name = serializers.CharField(source="ingredient.name")
    base_unit = serializers.CharField(source="ingredient.base_unit")
    quantity = qty()
    unit_cost = cost()
    value = MoneyField()
    received_quantity = qty(allow_null=True)
    variance = qty()
    variance_value = MoneyField()


class TransferLocationSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    is_commissary = serializers.BooleanField()


class TransferSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    number = serializers.IntegerField()
    status = serializers.ChoiceField(choices=TransferStatus.choices)
    from_location = TransferLocationSerializer()
    to_location = TransferLocationSerializer()
    notes = serializers.CharField()
    receive_notes = serializers.CharField()
    created_at = serializers.DateTimeField()
    sent_at = serializers.DateTimeField(allow_null=True)
    received_at = serializers.DateTimeField(allow_null=True)
    cancelled_at = serializers.DateTimeField(allow_null=True)
    lines = TransferLineSerializer(many=True)
