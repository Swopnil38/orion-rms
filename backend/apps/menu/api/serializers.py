from rest_framework import serializers

from apps.core.api.base import MoneyField

from ..models import Allergen, Course, DietaryTag, StationKey


class MenuWindowSerializer(serializers.Serializer):
    weekday = serializers.IntegerField(min_value=0, max_value=6)
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()


class MenuSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    sort_order = serializers.IntegerField()
    offered_here = serializers.BooleanField()
    windows = MenuWindowSerializer(many=True)


class MenuWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    sort_order = serializers.IntegerField(min_value=0, required=False)


class MenuAvailabilityWriteSerializer(serializers.Serializer):
    offered = serializers.BooleanField()
    windows = MenuWindowSerializer(many=True, required=False, default=list)


class CategorySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    menu_id = serializers.UUIDField()
    name = serializers.CharField()
    sort_order = serializers.IntegerField()
    color_index = serializers.IntegerField()


class CategoryWriteSerializer(serializers.Serializer):
    menu_id = serializers.UUIDField()
    name = serializers.CharField(max_length=120)
    sort_order = serializers.IntegerField(min_value=0, required=False)
    color_index = serializers.IntegerField(min_value=0, max_value=11, required=False)


class ItemSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    category_id = serializers.UUIDField()
    name = serializers.CharField()
    description = serializers.CharField()
    price = MoneyField()
    price_override = MoneyField(allow_null=True)
    effective_price = MoneyField()
    tax_category_id = serializers.UUIDField(allow_null=True)
    image_url = serializers.CharField()
    allergens = serializers.ListField(child=serializers.ChoiceField(choices=Allergen.choices))
    dietary_tags = serializers.ListField(child=serializers.ChoiceField(choices=DietaryTag.choices))
    station = serializers.ChoiceField(choices=StationKey.choices)
    course = serializers.ChoiceField(choices=Course.choices)
    sort_order = serializers.IntegerField()
    is_active = serializers.BooleanField()
    is_86d = serializers.BooleanField()
    modifier_group_ids = serializers.ListField(child=serializers.UUIDField())


class ItemWriteSerializer(serializers.Serializer):
    category_id = serializers.UUIDField()
    name = serializers.CharField(max_length=120)
    description = serializers.CharField(required=False, allow_blank=True)
    price = MoneyField()
    tax_category_id = serializers.UUIDField(required=False, allow_null=True)
    image_url = serializers.URLField(required=False, allow_blank=True)
    allergens = serializers.ListField(
        child=serializers.ChoiceField(choices=Allergen.choices), required=False
    )
    dietary_tags = serializers.ListField(
        child=serializers.ChoiceField(choices=DietaryTag.choices), required=False
    )
    station = serializers.ChoiceField(choices=StationKey.choices, required=False)
    course = serializers.ChoiceField(choices=Course.choices, required=False)
    sort_order = serializers.IntegerField(min_value=0, required=False)
    is_active = serializers.BooleanField(required=False)
    modifier_group_ids = serializers.ListField(child=serializers.UUIDField(), required=False)


class ItemPriceWriteSerializer(serializers.Serializer):
    price_override = MoneyField(allow_null=True)


class EightySixWriteSerializer(serializers.Serializer):
    is_86d = serializers.BooleanField()


class EightySixEntrySerializer(serializers.Serializer):
    item_id = serializers.UUIDField()
    item_name = serializers.CharField(source="item.name")
    reason = serializers.CharField(source="eighty_six_reason")
    since = serializers.DateTimeField(source="eighty_sixed_at")


class ModifierOptionSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    price_delta = MoneyField()
    child_group_ids = serializers.ListField(child=serializers.UUIDField())


class ModifierGroupSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    min_select = serializers.IntegerField()
    max_select = serializers.IntegerField()
    options = ModifierOptionSerializer(many=True)


class ModifierOptionWriteSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    name = serializers.CharField(max_length=120)
    price_delta = serializers.IntegerField(required=False, default=0)
    child_group_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False, default=list
    )


class ModifierGroupWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    min_select = serializers.IntegerField(min_value=0, required=False, default=0)
    max_select = serializers.IntegerField(min_value=0, required=False, default=1)
    options = ModifierOptionWriteSerializer(many=True)


class TaxCategorySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    rate_bp = serializers.IntegerField()


class TaxCategoryWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    rate_bp = serializers.IntegerField(min_value=0, max_value=10_000)


# --- POS catalog -------------------------------------------------------------------------------


class CatalogMenuSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    available_now = serializers.BooleanField()


class CatalogCategorySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    menu_id = serializers.UUIDField()
    name = serializers.CharField()
    color_index = serializers.IntegerField()


class CatalogItemSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    category_id = serializers.UUIDField()
    name = serializers.CharField()
    description = serializers.CharField()
    price = MoneyField()
    tax_rate_bp = serializers.IntegerField()
    is_86d = serializers.BooleanField()
    allergens = serializers.ListField(child=serializers.CharField())
    dietary_tags = serializers.ListField(child=serializers.CharField())
    station = serializers.CharField()
    course = serializers.CharField()
    image_url = serializers.CharField()
    modifier_group_ids = serializers.ListField(child=serializers.UUIDField())


class CatalogSerializer(serializers.Serializer):
    currency = serializers.CharField()
    menus = CatalogMenuSerializer(many=True)
    categories = CatalogCategorySerializer(many=True)
    items = CatalogItemSerializer(many=True)
    modifier_groups = ModifierGroupSerializer(many=True)
