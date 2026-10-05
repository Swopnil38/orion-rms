"""Guest engagement: loyalty (GST-03), campaigns (GST-04) and feedback (GST-05).

Guest DNA (GST-02) is derived on read from guests, orders and the loyalty ledger; it has no
table of its own, so it can never drift from the records it summarises.
"""

from django.db import models

from apps.core.models import AppendOnlyModel, LocationModel, TenantModel
from apps.core.money import MoneyField

# --- Settings ----------------------------------------------------------------------------------


class EngagementSettings(TenantModel):
    """One row per organization."""

    points_per_unit = models.PositiveSmallIntegerField(default=1)  # points per 1.00 spent
    quiet_hours_start = models.PositiveSmallIntegerField(default=21)  # local hour, inclusive
    quiet_hours_end = models.PositiveSmallIntegerField(default=9)  # local hour, exclusive
    feedback_enabled = models.BooleanField(default=True)
    feedback_delay_minutes = models.PositiveIntegerField(default=90)
    low_score_threshold = models.PositiveSmallIntegerField(default=2)  # alert at or below

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization"], name="engagement_settings_one_per_org")
        ]


# --- Loyalty (GST-03) --------------------------------------------------------------------------


class LoyaltyTier(TenantModel):
    name = models.CharField(max_length=40)
    min_points = models.PositiveIntegerField(default=0)  # lifetime points to reach the tier
    earn_multiplier_bp = models.PositiveIntegerField(default=10_000)  # 10000 = 1.0x

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "name"], name="loyalty_tier_name"),
            models.UniqueConstraint(
                fields=["organization", "min_points"], name="loyalty_tier_threshold"
            ),
        ]
        ordering = ["min_points"]


class LoyaltyReward(TenantModel):
    """A reward guests can redeem for a discount on a check."""

    name = models.CharField(max_length=80)
    points_cost = models.PositiveIntegerField()
    discount_amount = MoneyField()  # cents off the check
    requires_approval = models.BooleanField(default=False)  # a manager must approve each use
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["points_cost", "name"]


class LoyaltyAccount(TenantModel):
    """A guest's points, shared across every location of the organization.

    ``balance`` and ``lifetime_points`` are caches of the ledger, only changed together with a
    ledger entry under a row lock."""

    guest = models.OneToOneField(
        "guests.Guest", on_delete=models.PROTECT, related_name="+", db_index=True
    )
    balance = models.IntegerField(default=0)
    lifetime_points = models.IntegerField(default=0)
    tier = models.CharField(max_length=40, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)


class EntryKind(models.TextChoices):
    EARN = "earn", "Earned"
    EARN_REVERSAL = "earn_reversal", "Earn reversed"
    REDEEM = "redeem", "Redeemed"
    REDEEM_REVERSAL = "redeem_reversal", "Redemption reversed"
    ADJUST = "adjust", "Manual adjustment"
    FORFEIT = "forfeit", "Forfeited"


class PointsEntry(TenantModel, AppendOnlyModel):
    """Append-only points ledger. Balance = sum(points) per account."""

    account = models.ForeignKey(LoyaltyAccount, on_delete=models.PROTECT, related_name="entries")
    location = models.ForeignKey(
        "tenancy.Location", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    kind = models.CharField(max_length=16, choices=EntryKind.choices)
    points = models.IntegerField()  # signed
    balance_after = models.IntegerField()
    check_id = models.UUIDField(null=True, blank=True, db_index=True)
    redemption_id = models.UUIDField(null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        indexes = [models.Index(fields=["account", "created_at"])]


class RedemptionStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    REVERSED = "reversed", "Reversed"


class Redemption(TenantModel):
    """A reward applied to a check as a discount."""

    account = models.ForeignKey(LoyaltyAccount, on_delete=models.PROTECT, related_name="+")
    reward = models.ForeignKey(LoyaltyReward, on_delete=models.PROTECT, related_name="+")
    location = models.ForeignKey("tenancy.Location", on_delete=models.PROTECT, related_name="+")
    check_id = models.UUIDField(db_index=True)
    applied_discount_id = models.UUIDField()
    points = models.PositiveIntegerField()
    discount_amount = MoneyField()
    status = models.CharField(
        max_length=8, choices=RedemptionStatus.choices, default=RedemptionStatus.ACTIVE
    )
    approved_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    reversed_at = models.DateTimeField(null=True, blank=True)


# --- Campaigns (GST-04) ------------------------------------------------------------------------


class Channel(models.TextChoices):
    EMAIL = "email", "Email"
    SMS = "sms", "SMS"


class Segment(TenantModel):
    """Saved audience rules; evaluated at send time and always limited to consenting guests."""

    name = models.CharField(max_length=80)
    rules = models.JSONField(default=dict)
    archived_at = models.DateTimeField(null=True, blank=True)


class CampaignStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SCHEDULED = "scheduled", "Scheduled"
    SENT = "sent", "Sent"
    CANCELLED = "cancelled", "Cancelled"


class Campaign(TenantModel):
    location = models.ForeignKey("tenancy.Location", on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=120)
    segment = models.ForeignKey(Segment, on_delete=models.PROTECT, related_name="+")
    channel = models.CharField(max_length=8, choices=Channel.choices)
    subject = models.CharField(max_length=200, blank=True)
    body = models.TextField()
    status = models.CharField(
        max_length=10, choices=CampaignStatus.choices, default=CampaignStatus.DRAFT
    )
    source = models.CharField(max_length=16, default="manual")  # manual | pulse
    scheduled_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    sent_count = models.PositiveIntegerField(default=0)
    skipped_count = models.PositiveIntegerField(default=0)

    class Meta:
        indexes = [models.Index(fields=["organization", "status", "scheduled_at"])]


class RecipientStatus(models.TextChoices):
    QUEUED = "queued", "Queued"
    SKIPPED = "skipped", "Skipped"


class CampaignRecipient(TenantModel):
    """The send log: one row per guest per campaign, with why a guest was skipped."""

    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, related_name="recipients")
    guest = models.ForeignKey(
        "guests.Guest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    status = models.CharField(max_length=8, choices=RecipientStatus.choices)
    reason = models.CharField(max_length=24, blank=True)  # why skipped
    to = models.CharField(max_length=254, blank=True)  # blanked when the guest is anonymized
    message_id = models.UUIDField(null=True, blank=True)  # notifications.OutboundMessage

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["campaign", "guest"], name="campaign_recipient_once_per_guest"
            )
        ]


class OptOut(TenantModel):
    """An address that must not get marketing on a channel (unsubscribe link, SMS STOP).

    Only a keyed hash of the address is stored, so the suppression survives a guest's data
    deletion without keeping their contact details."""

    channel = models.CharField(max_length=8, choices=Channel.choices)
    address_hash = models.CharField(max_length=64)
    source = models.CharField(max_length=16)  # link | stop | staff
    guest = models.ForeignKey(
        "guests.Guest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "channel", "address_hash"], name="optout_unique"
            )
        ]


# --- Feedback (GST-05) -------------------------------------------------------------------------


class FeedbackStatus(models.TextChoices):
    PENDING = "pending", "Waiting to be sent"
    SENT = "sent", "Sent"
    ANSWERED = "answered", "Answered"
    SKIPPED = "skipped", "Not sent"


class Feedback(LocationModel):
    """A post-visit survey: created when a guest's check closes, answered via a private link."""

    guest = models.ForeignKey(
        "guests.Guest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    check_id = models.UUIDField(unique=True)
    status = models.CharField(
        max_length=8, choices=FeedbackStatus.choices, default=FeedbackStatus.PENDING
    )
    skip_reason = models.CharField(max_length=24, blank=True)
    send_after = models.DateTimeField()
    token_digest = models.CharField(max_length=64, blank=True, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    rating = models.PositiveSmallIntegerField(null=True, blank=True)  # 1..5
    comment = models.TextField(blank=True)  # UNTRUSTED guest text: never render as markup
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["location", "status", "send_after"])]
