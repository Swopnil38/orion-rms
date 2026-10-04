from __future__ import annotations

from typing import Any

from rest_framework import serializers

from apps.core.api.base import MoneyField

from ..models import DrawerMovementKind, Tender


class PaymentSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    check_id = serializers.UUIDField(source="check_ref_id")
    tender = serializers.CharField()
    status = serializers.CharField()
    amount = MoneyField()
    tip = MoneyField()
    refunded_amount = MoneyField()
    refunded_tip = MoneyField()
    cash_tendered = MoneyField(allow_null=True)
    change_given = MoneyField(allow_null=True)
    card_brand = serializers.CharField()
    card_last4 = serializers.CharField()
    failure_code = serializers.CharField()
    failure_message = serializers.CharField()
    seat = serializers.IntegerField(allow_null=True)
    created_at = serializers.DateTimeField()
    succeeded_at = serializers.DateTimeField(allow_null=True)


class TipOptionSerializer(serializers.Serializer):
    percent_bp = serializers.IntegerField()
    amount = MoneyField()


class CheckPaymentsSerializer(serializers.Serializer):
    payments = PaymentSerializer(many=True)
    total = MoneyField()
    paid_total = MoneyField()
    balance_due = MoneyField()
    pending = MoneyField()
    tip_options = TipOptionSerializer(many=True)


class PaymentCreateSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False, help_text="Client-generated UUIDv7 (offline cash).")
    tender = serializers.ChoiceField(choices=[Tender.CARD, Tender.CASH])
    amount = MoneyField()
    tip = MoneyField(required=False, default=0)
    seat = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    reader_id = serializers.CharField(max_length=64, required=False, allow_blank=True)
    tendered = MoneyField(required=False)
    drawer_id = serializers.UUIDField(required=False, allow_null=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["tender"] == Tender.CARD and not attrs.get("reader_id"):
            raise serializers.ValidationError({"reader_id": ["Pick a card reader."]})
        if attrs["tender"] == Tender.CASH and attrs.get("tendered") is None:
            raise serializers.ValidationError({"tendered": ["Enter the cash received."]})
        return attrs


class SplitPartSerializer(serializers.Serializer):
    label = serializers.CharField()  # type: ignore[assignment]
    amount = MoneyField()
    seat = serializers.IntegerField(allow_null=True)


class RefundCreateSerializer(serializers.Serializer):
    amount = MoneyField()
    tip_amount = MoneyField(required=False, default=0)
    reason = serializers.CharField(max_length=80)
    approval_token = serializers.CharField(required=False, allow_blank=True, max_length=200)
    drawer_id = serializers.UUIDField(required=False, allow_null=True)


class RefundSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    payment_id = serializers.UUIDField()
    amount = MoneyField()
    tip_amount = MoneyField()
    reason = serializers.CharField()
    status = serializers.CharField()


class ConnectionTokenSerializer(serializers.Serializer):
    secret = serializers.CharField()


class DrawerSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(max_length=40)


class DrawerOpenSerializer(serializers.Serializer):
    opening_float = MoneyField()


class DrawerMovementCreateSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=[DrawerMovementKind.PAY_IN, DrawerMovementKind.PAY_OUT])
    amount = MoneyField()
    reason = serializers.CharField(max_length=80)


class DrawerMovementSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    kind = serializers.CharField()
    amount = MoneyField()
    reason = serializers.CharField()
    created_at = serializers.DateTimeField()


class DrawerCloseSerializer(serializers.Serializer):
    counted_cash = MoneyField()


class DrawerSessionSerializer(serializers.Serializer):
    """``expected_cash`` and ``over_short`` are null unless the viewer may see cash variance."""

    id = serializers.UUIDField()
    drawer_id = serializers.UUIDField()
    drawer_name = serializers.CharField(source="drawer.name")
    status = serializers.CharField()
    business_day = serializers.DateField()
    opened_by_name = serializers.CharField(source="opened_by.full_name")
    opened_at = serializers.DateTimeField()
    opening_float = MoneyField()
    closed_at = serializers.DateTimeField(allow_null=True)
    counted_cash = MoneyField(allow_null=True)
    expected_cash = serializers.SerializerMethodField()
    over_short = serializers.SerializerMethodField()

    def _visible(self) -> bool:
        return bool(self.context.get("show_variance"))

    def _money(self, value: int | None) -> dict[str, Any] | None:
        if value is None or not self._visible():
            return None
        return {"amount": int(value), "currency": self.context.get("currency", "USD")}

    def get_expected_cash(self, obj: object) -> dict[str, Any] | None:
        value = getattr(obj, "expected_cash", None)
        if value is None and getattr(obj, "status", "") == "open":
            value = self.context.get("expected", {}).get(str(getattr(obj, "id", "")))
        return self._money(value)

    def get_over_short(self, obj: object) -> dict[str, Any] | None:
        return self._money(getattr(obj, "over_short", None))


class EmailReceiptSerializer(serializers.Serializer):
    email = serializers.EmailField(required=False)


class EmailReceiptResultSerializer(serializers.Serializer):
    queued = serializers.BooleanField()


class CheckReceiptLineSerializer(serializers.Serializer):
    name = serializers.CharField()
    quantity = serializers.IntegerField()
    modifiers = serializers.ListField(child=serializers.CharField())
    amount = MoneyField()
    comp = serializers.BooleanField()


class CheckReceiptDiscountSerializer(serializers.Serializer):
    name = serializers.CharField()
    amount = MoneyField()


class CheckReceiptPaymentSerializer(serializers.Serializer):
    tender = serializers.CharField()
    amount = MoneyField()
    tip = MoneyField()
    card = serializers.CharField()
    change = MoneyField()
    refunded = MoneyField()


class CheckReceiptSerializer(serializers.Serializer):
    check_id = serializers.UUIDField()
    number = serializers.IntegerField()
    location_name = serializers.CharField()
    table = serializers.CharField()
    server = serializers.CharField()
    opened_at = serializers.DateTimeField()
    closed_at = serializers.DateTimeField(allow_null=True)
    lines = CheckReceiptLineSerializer(many=True)
    discounts = CheckReceiptDiscountSerializer(many=True)
    subtotal = MoneyField()
    discount_total = MoneyField()
    service_charge_total = MoneyField()
    tax_total = MoneyField()
    prices_include_tax = serializers.BooleanField()
    total = MoneyField()
    tip_total = MoneyField()
    paid_total = MoneyField()
    balance_due = MoneyField()
    payments = CheckReceiptPaymentSerializer(many=True)
    text = serializers.CharField()
