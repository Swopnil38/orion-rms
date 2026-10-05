from django.urls import path

from . import views as v

L = "locations/<uuid:location_id>/"

urlpatterns = [
    path(L + "guests/<uuid:guest_id>/dna", v.GuestDnaView.as_view()),
    path(L + "engagement/settings", v.SettingsView.as_view()),
    path(L + "loyalty/tiers", v.TierListView.as_view()),
    path(L + "loyalty/tiers/<uuid:tier_id>", v.TierDetailView.as_view()),
    path(L + "loyalty/rewards", v.RewardListView.as_view()),
    path(L + "loyalty/rewards/<uuid:reward_id>", v.RewardDetailView.as_view()),
    path(L + "loyalty/redemptions", v.RedemptionListView.as_view()),
    path(L + "loyalty/redemptions/<uuid:redemption_id>", v.RedemptionDetailView.as_view()),
    path(L + "guests/<uuid:guest_id>/loyalty", v.GuestLoyaltyView.as_view()),
    path(L + "guests/<uuid:guest_id>/loyalty/adjust", v.GuestAdjustView.as_view()),
    path(L + "segments", v.SegmentListView.as_view()),
    path(L + "segments/preview", v.SegmentPreviewView.as_view()),
    path(L + "segments/<uuid:segment_id>", v.SegmentDetailView.as_view()),
    path(L + "campaigns", v.CampaignListView.as_view()),
    path(L + "campaigns/<uuid:campaign_id>", v.CampaignDetailView.as_view()),
    path(L + "campaigns/<uuid:campaign_id>/send", v.CampaignSendView.as_view()),
    path(L + "campaigns/<uuid:campaign_id>/cancel", v.CampaignCancelView.as_view()),
    path(L + "campaigns/<uuid:campaign_id>/recipients", v.CampaignRecipientsView.as_view()),
    path(L + "feedback", v.FeedbackListView.as_view()),
    path(L + "feedback/summary", v.FeedbackSummaryView.as_view()),
    path("public/feedback/<str:token>", v.PublicSurveyView.as_view()),
    path("public/unsubscribe/<str:token>", v.PublicUnsubscribeView.as_view()),
]
