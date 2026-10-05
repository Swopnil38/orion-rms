from rest_framework import serializers

from apps.core.api.base import MoneyField


class SalesRowSerializer(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()  # type: ignore[assignment]
    quantity = serializers.IntegerField()
    checks = serializers.IntegerField()
    covers = serializers.IntegerField()
    gross = MoneyField()
    discounts = MoneyField()
    net = MoneyField()
    tax = MoneyField()
    tips = MoneyField()


class TenderRowSerializer(serializers.Serializer):
    tender = serializers.CharField()
    count = serializers.IntegerField()
    amount = MoneyField()
    tips = MoneyField()
    refunds = MoneyField()


class VoidRowSerializer(serializers.Serializer):
    check_number = serializers.IntegerField()
    name = serializers.CharField()
    quantity = serializers.IntegerField()
    amount = MoneyField()
    reason = serializers.CharField()
    was_made = serializers.BooleanField(allow_null=True)
    server = serializers.CharField()


class DrawerRowSerializer(serializers.Serializer):
    drawer = serializers.CharField()
    opened_by = serializers.CharField()
    counted = MoneyField(allow_null=True)
    expected = MoneyField(allow_null=True)
    over_short = MoneyField(allow_null=True)


class TotalsSerializer(serializers.Serializer):
    gross = MoneyField()
    discounts = MoneyField()
    comps = MoneyField()
    net = MoneyField()
    service_charges = MoneyField()
    tax = MoneyField()
    tips = MoneyField()
    checks = serializers.IntegerField()
    covers = serializers.IntegerField()
    average_check = MoneyField()
    average_cover = MoneyField()


class EndOfDaySerializer(serializers.Serializer):
    location_name = serializers.CharField()
    business_day = serializers.DateField()
    totals = TotalsSerializer()
    by_category = SalesRowSerializer(many=True)
    by_item = SalesRowSerializer(many=True)
    by_server = SalesRowSerializer(many=True)
    by_channel = SalesRowSerializer(many=True)
    by_tender = TenderRowSerializer(many=True)
    voids = VoidRowSerializer(many=True)
    voided_checks = serializers.IntegerField()
    voided_checks_amount = MoneyField()
    comps = SalesRowSerializer(many=True)
    open_checks = serializers.IntegerField()
    labor_minutes = serializers.IntegerField()
    labor_cost = MoneyField()
    labor_percent_bp = serializers.IntegerField(allow_null=True)
    drawers = DrawerRowSerializer(many=True)
    over_short_total = MoneyField()


class ShiftReportSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    name = serializers.CharField()
    business_day = serializers.DateField()
    checks = serializers.IntegerField()
    covers = serializers.IntegerField()
    net = MoneyField()
    tips = MoneyField()
    card_tips = MoneyField()
    cash_collected = MoneyField()
    cash_owed = MoneyField()
    open_checks = serializers.IntegerField()


class SnapshotSerializer(serializers.Serializer):
    net_sales = MoneyField()
    open_sales = MoneyField()
    checks = serializers.IntegerField()
    covers = serializers.IntegerField()
    open_checks = serializers.IntegerField()
    average_ticket_minutes = serializers.FloatField(allow_null=True)
    labor_cost = MoneyField()
    labor_percent_bp = serializers.IntegerField(allow_null=True)


class TopItemSerializer(serializers.Serializer):
    name = serializers.CharField()
    quantity = serializers.IntegerField()
    net = MoneyField()


class DashboardSerializer(serializers.Serializer):
    business_day = serializers.DateField()
    as_of = serializers.DateTimeField()
    today = SnapshotSerializer()
    last_week = SnapshotSerializer()
    top_items = TopItemSerializer(many=True)
    eighty_sixed = serializers.ListField(child=serializers.CharField())


class TrendDaySerializer(serializers.Serializer):
    business_day = serializers.DateField()
    net_sales = MoneyField()
    covers = serializers.IntegerField()
    checks = serializers.IntegerField()


class TrendHourSerializer(serializers.Serializer):
    hour = serializers.IntegerField(min_value=0, max_value=23)
    net_sales = MoneyField()
    checks = serializers.IntegerField()


class TrendChannelSerializer(serializers.Serializer):
    channel = serializers.CharField()
    net_sales = MoneyField()
    checks = serializers.IntegerField()


class TrendSerializer(serializers.Serializer):
    business_day = serializers.DateField()
    days = TrendDaySerializer(many=True)
    hourly = TrendHourSerializer(many=True)
    sales_by_channel = TrendChannelSerializer(many=True)


class TipShareSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    name = serializers.CharField()
    role = serializers.CharField()
    minutes = serializers.IntegerField()
    points = serializers.IntegerField()
    amount = MoneyField()


class TipPoolSerializer(serializers.Serializer):
    method = serializers.CharField()
    start = serializers.DateField()
    end = serializers.DateField()
    pool = MoneyField()
    shares = TipShareSerializer(many=True)


def _qty() -> serializers.DecimalField:
    return serializers.DecimalField(max_digits=18, decimal_places=4)


class FoodCostLineSerializer(serializers.Serializer):
    ingredient_id = serializers.UUIDField()
    ingredient_name = serializers.CharField()
    base_unit = serializers.CharField()
    theoretical_quantity = _qty()
    actual_quantity = _qty()
    variance_quantity = _qty()
    waste_quantity = _qty()
    count_adjustment_quantity = _qty()
    theoretical_cost = MoneyField()
    actual_cost = MoneyField()
    variance_cost = MoneyField()
    waste_cost = MoneyField()
    count_adjustment_cost = MoneyField()


class FoodCostSerializer(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField()
    net_sales = MoneyField()
    theoretical_cost = MoneyField()
    actual_cost = MoneyField()
    variance_cost = MoneyField()
    theoretical_percent_bp = serializers.IntegerField(allow_null=True)
    actual_percent_bp = serializers.IntegerField(allow_null=True)
    variance_percent_bp = serializers.IntegerField(allow_null=True)
    lines = FoodCostLineSerializer(many=True)
