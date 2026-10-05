from rest_framework import serializers

from apps.core.api.base import MoneyField

CHANNELS = ["email", "sms"]


# --- Guest DNA ---------------------------------------------------------------------------------


class DnaLoyaltySerializer(serializers.Serializer):
    tier = serializers.CharField()
    balance = serializers.IntegerField()
    lifetime_points = serializers.IntegerField()


class DnaItemSerializer(serializers.Serializer):
    name = serializers.CharField()
    quantity = serializers.IntegerField()


class DnaPreferencesSerializer(serializers.Serializer):
    favorite_items = DnaItemSerializer(many=True)
    preferred_server = serializers.CharField(allow_null=True)
    preferred_section = serializers.CharField(allow_null=True)
    preferred_location = serializers.CharField(allow_null=True)


class DnaChurnSerializer(serializers.Serializer):
    at_risk = serializers.BooleanField()
    risk_bp = serializers.IntegerField(required=False)
    days_since_last_visit = serializers.IntegerField(required=False)
    usual_days_between_visits = serializers.IntegerField(required=False)
    model_version = serializers.CharField(required=False)


class DnaConsentSerializer(serializers.Serializer):
    marketing = serializers.BooleanField()


class GuestDnaSerializer(serializers.Serializer):
    guest_id = serializers.UUIDField()
    visit_count = serializers.IntegerField()
    no_show_count = serializers.IntegerField()
    first_visit_at = serializers.DateTimeField(allow_null=True)
    last_visit_at = serializers.DateTimeField(allow_null=True)
    lifetime_spend = MoneyField()
    average_spend = MoneyField()
    average_days_between_visits = serializers.FloatField(allow_null=True)
    visits_per_month = serializers.FloatField()
    allergies = serializers.ListField(child=serializers.CharField())
    tags = serializers.ListField(child=serializers.CharField())
    consent = DnaConsentSerializer()
    loyalty = DnaLoyaltySerializer(allow_null=True)
    preferences = DnaPreferencesSerializer(allow_null=True)
    churn = DnaChurnSerializer(allow_null=True)


# --- Loyalty -----------------------------------------------------------------------------------


class SettingsSerializer(serializers.Serializer):
    points_per_unit = serializers.IntegerField(min_value=0, max_value=100)
    quiet_hours_start = serializers.IntegerField(min_value=0, max_value=23)
    quiet_hours_end = serializers.IntegerField(min_value=0, max_value=23)
    feedback_enabled = serializers.BooleanField()
    feedback_delay_minutes = serializers.IntegerField(min_value=0, max_value=10_080)
    low_score_threshold = serializers.IntegerField(min_value=1, max_value=4)


class SettingsWriteSerializer(SettingsSerializer):
    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        for f in self.fields.values():
            f.required = False


class TierSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(max_length=40)
    min_points = serializers.IntegerField(min_value=0)
    earn_multiplier_bp = serializers.IntegerField(min_value=10_000, max_value=100_000)


class TierWriteSerializer(TierSerializer):
    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        for f in self.fields.values():
            f.required = False


class RewardSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(max_length=80)
    points_cost = serializers.IntegerField(min_value=1)
    discount_amount = MoneyField()
    requires_approval = serializers.BooleanField(default=False)
    is_active = serializers.BooleanField(default=True)


class RewardWriteSerializer(RewardSerializer):
    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        for f in self.fields.values():
            f.required = False


class PointsEntrySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    kind = serializers.CharField()
    points = serializers.IntegerField()
    balance_after = serializers.IntegerField()
    check_id = serializers.UUIDField(allow_null=True)
    note = serializers.CharField()
    created_at = serializers.DateTimeField()


class LoyaltyAccountSerializer(serializers.Serializer):
    guest_id = serializers.UUIDField()
    enrolled = serializers.BooleanField()
    balance = serializers.IntegerField()
    lifetime_points = serializers.IntegerField()
    tier = serializers.CharField()
    next_tier = serializers.CharField(allow_null=True)
    points_to_next_tier = serializers.IntegerField(allow_null=True)
    entries = PointsEntrySerializer(many=True)


class AdjustSerializer(serializers.Serializer):
    points = serializers.IntegerField()
    reason = serializers.CharField(max_length=200)


class BalanceSerializer(serializers.Serializer):
    balance = serializers.IntegerField()


class RedeemSerializer(serializers.Serializer):
    check_id = serializers.UUIDField()
    reward_id = serializers.UUIDField()
    approval_token = serializers.CharField(required=False, allow_blank=True)


class RedemptionSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    check_id = serializers.UUIDField()
    reward_name = serializers.CharField(source="reward.name")
    points = serializers.IntegerField()
    discount_amount = MoneyField()
    status = serializers.CharField()


# --- Campaigns ---------------------------------------------------------------------------------


class SegmentSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(max_length=80)
    rules = serializers.DictField()


class SegmentWriteSerializer(SegmentSerializer):
    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        for f in self.fields.values():
            f.required = False


class PreviewRequestSerializer(serializers.Serializer):
    rules = serializers.DictField()


class PreviewSerializer(serializers.Serializer):
    matched = serializers.IntegerField()
    email = serializers.IntegerField()
    sms = serializers.IntegerField()


class CampaignSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    segment_id = serializers.UUIDField()
    segment_name = serializers.CharField(source="segment.name")
    channel = serializers.CharField()
    subject = serializers.CharField()
    body = serializers.CharField()
    status = serializers.CharField()
    source = serializers.CharField()  # type: ignore[assignment]
    scheduled_at = serializers.DateTimeField(allow_null=True)
    sent_at = serializers.DateTimeField(allow_null=True)
    sent_count = serializers.IntegerField()
    skipped_count = serializers.IntegerField()
    created_at = serializers.DateTimeField()


class CampaignWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    segment_id = serializers.UUIDField()
    channel = serializers.ChoiceField(choices=CHANNELS)
    subject = serializers.CharField(max_length=200, required=False, allow_blank=True)
    body = serializers.CharField(max_length=5000)


class CampaignPatchSerializer(CampaignWriteSerializer):
    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        for f in self.fields.values():
            f.required = False


class SendCampaignSerializer(serializers.Serializer):
    at = serializers.DateTimeField(required=False)


class RecipientSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    guest_name = serializers.SerializerMethodField()
    status = serializers.CharField()
    reason = serializers.CharField()
    to = serializers.CharField()
    created_at = serializers.DateTimeField()

    def get_guest_name(self, obj: object) -> str:
        guest = getattr(obj, "guest", None)
        return str(guest.display_name) if guest else ""


# --- Feedback ----------------------------------------------------------------------------------


class FeedbackSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    rating = serializers.IntegerField()
    comment = serializers.CharField()  # plain text from the guest; render as text, never markup
    guest_name = serializers.SerializerMethodField()
    answered_at = serializers.DateTimeField()

    def get_guest_name(self, obj: object) -> str:
        guest = getattr(obj, "guest", None)
        return str(guest.display_name) if guest else ""


class FeedbackSummarySerializer(serializers.Serializer):
    responses = serializers.IntegerField()
    average_rating_x100 = serializers.IntegerField()
    distribution = serializers.DictField(child=serializers.IntegerField())
    sent = serializers.IntegerField()


class SurveyInfoSerializer(serializers.Serializer):
    place = serializers.CharField()
    answered = serializers.BooleanField()
    rating = serializers.IntegerField(allow_null=True)


class SurveyAnswerSerializer(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(max_length=1000, required=False, allow_blank=True)


class UnsubscribeInfoSerializer(serializers.Serializer):
    channel = serializers.CharField()


class DetailSerializer(serializers.Serializer):
    detail = serializers.CharField()
