from __future__ import annotations

from typing import Any
from uuid import UUID

from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts import permissions as perms
from apps.core.access import PUBLIC
from apps.core.api.base import LocationAPIView
from apps.guests import selectors as guest_selectors

from .. import campaign_services, feedback_services, selectors, services
from . import serializers as s

SETTINGS_KEYS = tuple(s.SettingsSerializer().fields)


class Base(LocationAPIView):
    def ctx(self) -> dict[str, Any]:
        return {"currency": self.location.currency}


# --- Guest DNA (GST-02) ------------------------------------------------------------------------


class GuestDnaView(Base):
    required_permissions = {"get": perms.GUESTS_VIEW}

    @extend_schema(responses=s.GuestDnaSerializer, operation_id="guest_dna")
    def get(self, request: Request, location_id: str, guest_id: str) -> Response:
        guest = guest_selectors.get_guest(self.organization, guest_id)
        dna = selectors.guest_dna(self.organization, guest, timezone.now())
        return Response(s.GuestDnaSerializer(dna, context=self.ctx()).data)


# --- Loyalty (GST-03) --------------------------------------------------------------------------


class SettingsView(Base):
    required_permissions = {"get": perms.LOYALTY_VIEW, "patch": perms.LOYALTY_MANAGE}

    def row(self, row: Any) -> Response:
        return Response(s.SettingsSerializer({k: getattr(row, k) for k in SETTINGS_KEYS}).data)

    @extend_schema(responses=s.SettingsSerializer, operation_id="engagement_settings")
    def get(self, request: Request, location_id: str) -> Response:
        return self.row(selectors.settings_for(self.organization))

    @extend_schema(
        request=s.SettingsWriteSerializer,
        responses=s.SettingsSerializer,
        operation_id="engagement_settings_update",
    )
    def patch(self, request: Request, location_id: str) -> Response:
        row = services.update_settings(
            organization=self.organization,
            data=self.validated(s.SettingsWriteSerializer, partial=True),
            actor=self.actor,
        )
        return self.row(row)


class TierListView(Base):
    required_permissions = {"get": perms.LOYALTY_VIEW, "post": perms.LOYALTY_MANAGE}

    @extend_schema(responses=s.TierSerializer(many=True), operation_id="loyalty_tiers")
    def get(self, request: Request, location_id: str) -> Response:
        services.ensure_program(organization=self.organization)
        return Response(s.TierSerializer(selectors.tiers(self.organization), many=True).data)

    @extend_schema(
        request=s.TierSerializer,
        responses={201: s.TierSerializer},
        operation_id="loyalty_tier_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        tier = services.save_tier(
            organization=self.organization,
            data=self.validated(s.TierSerializer),
            actor=self.actor,
        )
        return Response(s.TierSerializer(tier).data, status=status.HTTP_201_CREATED)


class TierDetailView(Base):
    required_permissions = {"patch": perms.LOYALTY_MANAGE}

    @extend_schema(
        request=s.TierWriteSerializer,
        responses=s.TierSerializer,
        operation_id="loyalty_tier_update",
    )
    def patch(self, request: Request, location_id: str, tier_id: str) -> Response:
        from apps.core.lookups import get_or_404

        tier = get_or_404(selectors.tiers(self.organization), tier_id)
        tier = services.save_tier(
            organization=self.organization,
            data=self.validated(s.TierWriteSerializer, partial=True),
            tier=tier,
            actor=self.actor,
        )
        return Response(s.TierSerializer(tier).data)


class RewardListView(Base):
    required_permissions = {"get": perms.LOYALTY_VIEW, "post": perms.LOYALTY_MANAGE}

    @extend_schema(responses=s.RewardSerializer(many=True), operation_id="loyalty_rewards")
    def get(self, request: Request, location_id: str) -> Response:
        rows = selectors.rewards(
            self.organization, active_only=not self.has_perm(perms.LOYALTY_MANAGE)
        )
        return Response(s.RewardSerializer(rows, many=True, context=self.ctx()).data)

    @extend_schema(
        request=s.RewardSerializer,
        responses={201: s.RewardSerializer},
        operation_id="loyalty_reward_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        reward = services.save_reward(
            organization=self.organization,
            data=self.validated(s.RewardSerializer),
            actor=self.actor,
        )
        return Response(
            s.RewardSerializer(reward, context=self.ctx()).data, status=status.HTTP_201_CREATED
        )


class RewardDetailView(Base):
    required_permissions = {"patch": perms.LOYALTY_MANAGE}

    @extend_schema(
        request=s.RewardWriteSerializer,
        responses=s.RewardSerializer,
        operation_id="loyalty_reward_update",
    )
    def patch(self, request: Request, location_id: str, reward_id: str) -> Response:
        reward = selectors.get_reward(self.organization, reward_id)
        reward = services.save_reward(
            organization=self.organization,
            data=self.validated(s.RewardWriteSerializer, partial=True),
            reward=reward,
            actor=self.actor,
        )
        return Response(s.RewardSerializer(reward, context=self.ctx()).data)


class GuestLoyaltyView(Base):
    required_permissions = {"get": perms.LOYALTY_VIEW}

    @extend_schema(responses=s.LoyaltyAccountSerializer, operation_id="guest_loyalty")
    def get(self, request: Request, location_id: str, guest_id: str) -> Response:
        guest = guest_selectors.get_guest(self.organization, guest_id)
        account = selectors.account_for(self.organization, guest.id)
        tiers = list(selectors.tiers(self.organization))
        lifetime = account.lifetime_points if account else 0
        upcoming = next((t for t in tiers if t.min_points > lifetime), None)
        data = {
            "guest_id": guest.id,
            "enrolled": account is not None,
            "balance": account.balance if account else 0,
            "lifetime_points": lifetime,
            "tier": account.tier if account else "",
            "next_tier": upcoming.name if upcoming else None,
            "points_to_next_tier": upcoming.min_points - lifetime if upcoming else None,
            "entries": list(selectors.entries(account)) if account else [],
        }
        return Response(s.LoyaltyAccountSerializer(data).data)


class GuestAdjustView(Base):
    required_permissions = {"post": perms.LOYALTY_MANAGE}
    idempotency_required = True

    @extend_schema(
        request=s.AdjustSerializer,
        responses=s.BalanceSerializer,
        operation_id="guest_loyalty_adjust",
    )
    def post(self, request: Request, location_id: str, guest_id: str) -> Response:
        guest = guest_selectors.get_guest(self.organization, guest_id)
        data = self.validated(s.AdjustSerializer)
        balance = services.adjust_points(
            organization=self.organization,
            guest_id=guest.id,
            points=data["points"],
            reason=data["reason"],
            actor=self.actor,
        )
        return Response({"balance": balance})


class RedemptionListView(Base):
    required_permissions = {"post": perms.LOYALTY_REDEEM}
    idempotency_required = True

    @extend_schema(
        request=s.RedeemSerializer,
        responses={201: s.RedemptionSerializer},
        operation_id="loyalty_redeem",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.RedeemSerializer)
        redemption = services.redeem(
            location=self.location,
            check_id=data["check_id"],
            reward_id=data["reward_id"],
            actor=self.actor,
            approval_token=data.get("approval_token") or None,
        )
        redemption.refresh_from_db()
        return Response(
            s.RedemptionSerializer(
                selectors.get_redemption(self.organization, self.location, redemption.id),
                context=self.ctx(),
            ).data,
            status=status.HTTP_201_CREATED,
        )


class RedemptionDetailView(Base):
    required_permissions = {"delete": perms.LOYALTY_REDEEM}

    @extend_schema(responses={204: None}, operation_id="loyalty_redemption_reverse")
    def delete(self, request: Request, location_id: str, redemption_id: str) -> Response:
        services.reverse_redemption(
            location=self.location,
            redemption_id=UUID(str(redemption_id)),
            actor=self.actor,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Campaigns (GST-04) ------------------------------------------------------------------------


class SegmentListView(Base):
    required_permissions = {"get": perms.CAMPAIGNS_VIEW, "post": perms.CAMPAIGNS_MANAGE}

    @extend_schema(responses=s.SegmentSerializer(many=True), operation_id="segments_list")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(s.SegmentSerializer(selectors.segments(self.organization), many=True).data)

    @extend_schema(
        request=s.SegmentSerializer,
        responses={201: s.SegmentSerializer},
        operation_id="segments_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.SegmentSerializer)
        segment = campaign_services.save_segment(
            organization=self.organization, name=data["name"], rules=data["rules"], actor=self.actor
        )
        return Response(s.SegmentSerializer(segment).data, status=status.HTTP_201_CREATED)


class SegmentDetailView(Base):
    required_permissions = {"patch": perms.CAMPAIGNS_MANAGE, "delete": perms.CAMPAIGNS_MANAGE}

    @extend_schema(
        request=s.SegmentWriteSerializer,
        responses=s.SegmentSerializer,
        operation_id="segments_update",
    )
    def patch(self, request: Request, location_id: str, segment_id: str) -> Response:
        segment = selectors.get_segment(self.organization, segment_id)
        data = self.validated(s.SegmentWriteSerializer, partial=True)
        segment = campaign_services.save_segment(
            organization=self.organization,
            name=data.get("name", segment.name),
            rules=data.get("rules", segment.rules),
            segment=segment,
        )
        return Response(s.SegmentSerializer(segment).data)

    @extend_schema(responses={204: None}, operation_id="segments_archive")
    def delete(self, request: Request, location_id: str, segment_id: str) -> Response:
        campaign_services.archive_segment(
            segment=selectors.get_segment(self.organization, segment_id)
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class SegmentPreviewView(Base):
    """How many consenting guests a set of rules reaches, per channel. Counts only."""

    required_permissions = {"post": perms.CAMPAIGNS_VIEW}

    @extend_schema(
        request=s.PreviewRequestSerializer,
        responses=s.PreviewSerializer,
        operation_id="segments_preview",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.PreviewRequestSerializer)
        return Response(
            campaign_services.preview_audience(organization=self.organization, rules=data["rules"])
        )


class CampaignListView(Base):
    required_permissions = {"get": perms.CAMPAIGNS_VIEW, "post": perms.CAMPAIGNS_MANAGE}

    @extend_schema(responses=s.CampaignSerializer(many=True), operation_id="campaigns_list")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(
            s.CampaignSerializer(selectors.campaigns(self.organization)[:100], many=True).data
        )

    @extend_schema(
        request=s.CampaignWriteSerializer,
        responses={201: s.CampaignSerializer},
        operation_id="campaigns_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.CampaignWriteSerializer)
        campaign = campaign_services.create_campaign(
            location=self.location,
            name=data["name"],
            segment_id=data["segment_id"],
            channel=data["channel"],
            subject=data.get("subject", ""),
            body=data["body"],
            actor=self.actor,
        )
        campaign = selectors.get_campaign(self.organization, campaign.id)
        return Response(s.CampaignSerializer(campaign).data, status=status.HTTP_201_CREATED)


class CampaignDetailView(Base):
    required_permissions = {"get": perms.CAMPAIGNS_VIEW, "patch": perms.CAMPAIGNS_MANAGE}

    @extend_schema(responses=s.CampaignSerializer, operation_id="campaigns_retrieve")
    def get(self, request: Request, location_id: str, campaign_id: str) -> Response:
        return Response(
            s.CampaignSerializer(selectors.get_campaign(self.organization, campaign_id)).data
        )

    @extend_schema(
        request=s.CampaignPatchSerializer,
        responses=s.CampaignSerializer,
        operation_id="campaigns_update",
    )
    def patch(self, request: Request, location_id: str, campaign_id: str) -> Response:
        campaign = selectors.get_campaign(self.organization, campaign_id)
        campaign_services.update_campaign(
            campaign=campaign, data=self.validated(s.CampaignPatchSerializer, partial=True)
        )
        return Response(
            s.CampaignSerializer(selectors.get_campaign(self.organization, campaign_id)).data
        )


class CampaignSendView(Base):
    """Approve a draft: it is delivered now, or from ``at``, never during quiet hours."""

    required_permissions = {"post": perms.CAMPAIGNS_SEND}
    idempotency_required = True

    @extend_schema(
        request=s.SendCampaignSerializer,
        responses=s.CampaignSerializer,
        operation_id="campaigns_send",
    )
    def post(self, request: Request, location_id: str, campaign_id: str) -> Response:
        campaign = selectors.get_campaign(self.organization, campaign_id)
        campaign_services.send_campaign(
            campaign=campaign,
            actor=self.actor,
            at=self.validated(s.SendCampaignSerializer).get("at"),
        )
        return Response(
            s.CampaignSerializer(selectors.get_campaign(self.organization, campaign_id)).data
        )


class CampaignCancelView(Base):
    required_permissions = {"post": perms.CAMPAIGNS_MANAGE}

    @extend_schema(request=None, responses=s.CampaignSerializer, operation_id="campaigns_cancel")
    def post(self, request: Request, location_id: str, campaign_id: str) -> Response:
        campaign = selectors.get_campaign(self.organization, campaign_id)
        campaign_services.cancel_campaign(campaign=campaign, actor=self.actor)
        return Response(
            s.CampaignSerializer(selectors.get_campaign(self.organization, campaign_id)).data
        )


class CampaignRecipientsView(Base):
    """The send log: who was messaged and who was skipped, and why."""

    required_permissions = {"get": perms.CAMPAIGNS_VIEW}

    @extend_schema(responses=s.RecipientSerializer(many=True), operation_id="campaigns_recipients")
    def get(self, request: Request, location_id: str, campaign_id: str) -> Response:
        campaign = selectors.get_campaign(self.organization, campaign_id)
        return Response(
            s.RecipientSerializer(
                selectors.recipients(campaign).order_by("created_at")[:500], many=True
            ).data
        )


# --- Feedback (GST-05) -------------------------------------------------------------------------


class FeedbackListView(Base):
    required_permissions = {"get": perms.FEEDBACK_VIEW}

    @extend_schema(
        parameters=[OpenApiParameter("max_rating", int, required=False)],
        responses=s.FeedbackSerializer(many=True),
        operation_id="feedback_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        raw = request.query_params.get("max_rating", "")
        rows = selectors.feedback_list(
            self.location, max_rating=int(raw) if raw.isdigit() else None
        )
        return Response(s.FeedbackSerializer(rows[:200], many=True).data)


class FeedbackSummaryView(Base):
    required_permissions = {"get": perms.FEEDBACK_VIEW}

    @extend_schema(responses=s.FeedbackSummarySerializer, operation_id="feedback_summary")
    def get(self, request: Request, location_id: str) -> Response:
        from datetime import timedelta

        since = timezone.now() - timedelta(days=30)
        return Response(selectors.feedback_summary(self.location, since))


# --- Public (no sign-in): survey link and unsubscribe link ---------------------------------------


class PublicSurveyView(APIView):
    """The guest's survey page. The long random token in the link is the credential."""

    required_permissions = {"get": PUBLIC, "post": PUBLIC}
    authentication_classes: list[Any] = []
    public_no_csrf = True  # token link, no cookies or session: nothing for CSRF to protect
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "feedback"

    @extend_schema(responses=s.SurveyInfoSerializer, operation_id="public_survey")
    def get(self, request: Request, token: str) -> Response:
        return Response(feedback_services.survey_info(token=token))

    @extend_schema(
        request=s.SurveyAnswerSerializer,
        responses=s.SurveyInfoSerializer,
        operation_id="public_survey_answer",
    )
    def post(self, request: Request, token: str) -> Response:
        data = s.SurveyAnswerSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        feedback_services.submit(
            token=token,
            rating=data.validated_data["rating"],
            comment=data.validated_data.get("comment", ""),
        )
        return Response(feedback_services.survey_info(token=token))


class PublicUnsubscribeView(APIView):
    """GET only tells the page what it is about to switch off (mail scanners prefetch links);
    POST does it."""

    required_permissions = {"get": PUBLIC, "post": PUBLIC}
    authentication_classes: list[Any] = []
    public_no_csrf = True  # token link, no cookies or session: nothing for CSRF to protect
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "feedback"

    @extend_schema(responses=s.UnsubscribeInfoSerializer, operation_id="public_unsubscribe_info")
    def get(self, request: Request, token: str) -> Response:
        data = campaign_services.read_unsubscribe_token(token)
        return Response({"channel": data["channel"]})

    @extend_schema(
        request=None, responses=s.UnsubscribeInfoSerializer, operation_id="public_unsubscribe"
    )
    def post(self, request: Request, token: str) -> Response:
        return Response({"channel": campaign_services.unsubscribe_by_token(token=token)})
