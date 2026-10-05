from __future__ import annotations

from rest_framework import serializers

from apps.core.api.base import MoneyField

from ..models import DepositStatus, GuestOrderStatus

# --- Online booking (FOH-05) ---


class DepositTermsSerializer(serializers.Serializer):
    per_cover = MoneyField()
    min_party_size = serializers.IntegerField()
    dates = serializers.ListField(child=serializers.DateField())


class BookingRulesSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    party_size_max = serializers.IntegerField()
    max_days_ahead = serializers.IntegerField()
    min_notice_minutes = serializers.IntegerField()
    slot_minutes = serializers.IntegerField()
    cancel_cutoff_hours = serializers.IntegerField()
    cancellation_policy = serializers.CharField()
    deposit = DepositTermsSerializer()
    captcha_required = serializers.BooleanField()
    captcha_site_key = serializers.CharField()


class PublicLocationSerializer(serializers.Serializer):
    slug = serializers.CharField()
    name = serializers.CharField()
    address = serializers.CharField()
    phone = serializers.CharField()
    timezone = serializers.CharField()
    currency = serializers.CharField()
    booking = BookingRulesSerializer()


class SlotSerializer(serializers.Serializer):
    starts_at = serializers.DateTimeField()
    available = serializers.BooleanField()


class PublicAvailabilitySerializer(serializers.Serializer):
    date = serializers.DateField()
    party_size = serializers.IntegerField()
    deposit = MoneyField(help_text="Deposit a party of this size owes on this date (0 = none).")
    slots = SlotSerializer(many=True)


class BookInSerializer(serializers.Serializer):
    starts_at = serializers.DateTimeField()
    party_size = serializers.IntegerField(min_value=1, max_value=50)
    name = serializers.CharField(max_length=120)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    email = serializers.EmailField(max_length=254, required=False, allow_blank=True, default="")
    notes = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    occasion = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    captcha_token = serializers.CharField(
        max_length=2048, required=False, allow_blank=True, default=""
    )


class ModifyBookingInSerializer(serializers.Serializer):
    starts_at = serializers.DateTimeField(required=False)
    party_size = serializers.IntegerField(min_value=1, max_value=50, required=False)


class DepositSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=DepositStatus.choices)
    amount = MoneyField()
    client_secret = serializers.CharField(help_text="Payment Element secret; empty unless due.")
    publishable_key = serializers.CharField()
    expires_at = serializers.DateTimeField()


class BookingPlaceSerializer(serializers.Serializer):
    name = serializers.CharField()
    address = serializers.CharField()
    phone = serializers.CharField()
    timezone = serializers.CharField()


class BookingSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.CharField(
        help_text="A reservation status, or pending_deposit while the card hold is due."
    )
    starts_at = serializers.DateTimeField()
    party_size = serializers.IntegerField()
    duration_minutes = serializers.IntegerField()
    occasion = serializers.CharField()
    notes = serializers.CharField()
    location = BookingPlaceSerializer()
    cancellation_policy = serializers.CharField()
    free_change_until = serializers.DateTimeField()
    can_change = serializers.BooleanField()
    can_cancel = serializers.BooleanField()
    deposit = DepositSerializer(allow_null=True)


class BookingResultSerializer(serializers.Serializer):
    booking = BookingSerializer()
    manage_token = serializers.CharField(
        help_text="Signed link token for this one booking; keep it private."
    )


# --- QR table ordering and pay (FOH-06) ---


class TableInfoSerializer(serializers.Serializer):
    location_name = serializers.CharField()
    table_name = serializers.CharField()
    currency = serializers.CharField()
    ordering_enabled = serializers.BooleanField()
    payment_enabled = serializers.BooleanField()
    auto_send = serializers.BooleanField()
    seated = serializers.BooleanField()
    has_check = serializers.BooleanField()


class MenuInfoSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()


class MenuCategorySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    menu_id = serializers.UUIDField()
    name = serializers.CharField()


class MenuOptionSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    price_delta = MoneyField()
    child_group_ids = serializers.ListField(child=serializers.UUIDField())


class MenuGroupSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    min_select = serializers.IntegerField()
    max_select = serializers.IntegerField()
    options = MenuOptionSerializer(many=True)


class MenuItemSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    category_id = serializers.UUIDField()
    name = serializers.CharField()
    description = serializers.CharField()
    price = MoneyField()
    available = serializers.BooleanField()
    allergens = serializers.ListField(child=serializers.CharField())
    dietary_tags = serializers.ListField(child=serializers.CharField())
    image_url = serializers.CharField()
    modifier_group_ids = serializers.ListField(child=serializers.UUIDField())


class PublicMenuSerializer(serializers.Serializer):
    location_name = serializers.CharField()
    currency = serializers.CharField()
    menus = MenuInfoSerializer(many=True)
    categories = MenuCategorySerializer(many=True)
    items = MenuItemSerializer(many=True)
    modifier_groups = MenuGroupSerializer(many=True)


class CartLineSerializer(serializers.Serializer):
    item_id = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=1, max_value=20, default=1)
    modifiers = serializers.ListField(
        child=serializers.DictField(), max_length=30, required=False, default=list
    )
    notes = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    allergy = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class CartSerializer(serializers.Serializer):
    client_id = serializers.UUIDField(help_text="Chosen by the guest's device; makes retries safe.")
    items = serializers.ListField(child=CartLineSerializer(), min_length=1, max_length=20)
    note = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class GuestOrderSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    client_id = serializers.UUIDField()
    status = serializers.ChoiceField(choices=GuestOrderStatus.choices)


class GuestCheckItemSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    quantity = serializers.IntegerField()
    modifiers = serializers.ListField(child=serializers.CharField())
    status = serializers.CharField()
    origin = serializers.CharField(help_text="staff or guest: who added the line.")
    line_total = MoneyField()


class GuestTipOptionSerializer(serializers.Serializer):
    percent_bp = serializers.IntegerField()
    amount = MoneyField()


class GuestCheckSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    number = serializers.IntegerField()
    items = GuestCheckItemSerializer(many=True)
    subtotal = MoneyField()
    discount_total = MoneyField()
    service_charge_total = MoneyField()
    tax_total = MoneyField()
    total = MoneyField()
    paid_total = MoneyField()
    balance_due = MoneyField()
    payable_now = MoneyField()
    tip_options = GuestTipOptionSerializer(many=True)
    awaiting_confirmation = serializers.BooleanField()


class TableCheckSerializer(serializers.Serializer):
    currency = serializers.CharField()
    check = GuestCheckSerializer(allow_null=True)


class GuestPaymentInSerializer(serializers.Serializer):
    client_id = serializers.UUIDField()
    amount = MoneyField(required=False, help_text="Omit to pay everything still due.")
    ways = serializers.IntegerField(
        min_value=2, max_value=20, required=False, help_text="Pay one even share of this many."
    )
    tip = MoneyField(required=False, default=0)


class GuestPaymentSerializer(serializers.Serializer):
    payment_id = serializers.UUIDField()
    status = serializers.CharField()
    amount = MoneyField()
    tip = MoneyField()
    currency = serializers.CharField()
    client_secret = serializers.CharField()
    publishable_key = serializers.CharField()


class GuestPaymentResultSerializer(serializers.Serializer):
    payment_id = serializers.UUIDField()
    status = serializers.CharField()
    failure_message = serializers.CharField()
    check_closed = serializers.BooleanField()


class ReceiptLineSerializer(serializers.Serializer):
    name = serializers.CharField()
    quantity = serializers.IntegerField()
    modifiers = serializers.ListField(child=serializers.CharField())
    amount = MoneyField()
    comp = serializers.BooleanField()


class ReceiptDiscountSerializer(serializers.Serializer):
    name = serializers.CharField()
    amount = MoneyField()


class GuestReceiptSerializer(serializers.Serializer):
    location_name = serializers.CharField()
    number = serializers.IntegerField()
    table = serializers.CharField()
    currency = serializers.CharField()
    lines = ReceiptLineSerializer(many=True)
    discounts = ReceiptDiscountSerializer(many=True)
    subtotal = MoneyField()
    service_charge_total = MoneyField()
    tax_total = MoneyField()
    prices_include_tax = serializers.BooleanField()
    total = MoneyField()
    paid = MoneyField()
    tip = MoneyField()
    balance_due = MoneyField()
    paid_at = serializers.DateTimeField(allow_null=True)


class ReceiptEmailInSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)


class ReceiptEmailSerializer(serializers.Serializer):
    queued = serializers.BooleanField()


# --- Staff: settings, QR codes, guest orders ---


class PublicSettingsSerializer(serializers.Serializer):
    public_slug = serializers.SlugField(max_length=80, allow_null=True, allow_blank=True)
    booking_enabled = serializers.BooleanField()
    booking_max_days_ahead = serializers.IntegerField(min_value=1, max_value=365)
    booking_min_notice_minutes = serializers.IntegerField(min_value=0, max_value=10080)
    booking_party_size_max = serializers.IntegerField(min_value=1, max_value=50)
    booking_slot_minutes = serializers.IntegerField(min_value=5, max_value=240)
    booking_first_slot = serializers.TimeField()
    booking_last_slot = serializers.TimeField()
    booking_closed_weekdays = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=6), max_length=7
    )
    require_captcha = serializers.BooleanField()
    cancellation_policy = serializers.CharField(max_length=1000, allow_blank=True)
    cancel_cutoff_hours = serializers.IntegerField(min_value=0, max_value=720)
    deposit_per_cover = MoneyField()
    deposit_min_party_size = serializers.IntegerField(min_value=1, max_value=50)
    deposit_dates = serializers.ListField(child=serializers.DateField(), max_length=366)
    qr_ordering_enabled = serializers.BooleanField()
    qr_payment_enabled = serializers.BooleanField()
    qr_auto_send = serializers.BooleanField()
    qr_token_version = serializers.IntegerField(read_only=True)


class PublicSettingsWriteSerializer(PublicSettingsSerializer):
    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        for field in self.fields.values():
            field.required = False


class TableQrSerializer(serializers.Serializer):
    table_id = serializers.UUIDField()
    table_name = serializers.CharField()
    token = serializers.CharField()
    path = serializers.CharField(help_text="Frontend path to encode in the QR code.")


class StaffGuestOrderItemSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    quantity = serializers.IntegerField()
    modifiers = serializers.ListField(child=serializers.CharField())
    notes = serializers.CharField()
    allergy = serializers.CharField()
    status = serializers.CharField()


class StaffGuestOrderSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.ChoiceField(choices=GuestOrderStatus.choices)
    table_id = serializers.UUIDField()
    table_name = serializers.CharField()
    check_id = serializers.UUIDField()
    note = serializers.CharField()
    created_at = serializers.DateTimeField()
    decided_at = serializers.DateTimeField(allow_null=True)
    items = StaffGuestOrderItemSerializer(many=True)
