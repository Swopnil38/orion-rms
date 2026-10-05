from django.urls import path

from . import host, sage
from . import nexus as nexus_views
from . import views as v

P = "locations/<uuid:location_id>/alerts"
L = "locations/<uuid:location_id>/"

urlpatterns = [
    path(P, v.AlertFeedView.as_view()),
    path(P + "/summary", v.AlertSummaryView.as_view()),
    path(P + "/<uuid:rec_id>", v.AlertDetailView.as_view()),
    path(P + "/<uuid:rec_id>/approve", v.AlertApproveView.as_view(), {"action": "approve"}),
    path(P + "/<uuid:rec_id>/dismiss", v.AlertDismissView.as_view(), {"action": "dismiss"}),
    path(P + "/<uuid:rec_id>/snooze", v.AlertSnoozeView.as_view(), {"action": "snooze"}),
    path("locations/<uuid:location_id>/forecast", v.ForecastView.as_view()),
    # AI-NEXUS / KDS-07
    path(L + "kitchen/cook-times", nexus_views.CookTimesView.as_view()),
    path(L + "kitchen/load", nexus_views.KitchenLoadView.as_view()),
    path(L + "kitchen/pacing", nexus_views.PacingView.as_view()),
    # AI-SAGE / MNU-06, POS-10
    path(L + "menu/engineering", sage.MenuEngineeringView.as_view()),
    path(L + "menu/upsell", sage.UpsellView.as_view()),
    path(L + "menu/upsell/accepted", sage.UpsellAcceptedView.as_view()),
    path(L + "menu/upsell-settings", sage.UpsellSettingsView.as_view()),
    path(L + "menu/items/<uuid:item_id>/description-draft", sage.DescriptionDraftView.as_view()),
    # AI-HOST
    path(L + "floor/suggest-table", host.SuggestTableView.as_view()),
    path(L + "floor/turn-times", host.TurnTimesView.as_view()),
    path(L + "waitlist/eta", host.WaitlistEtaView.as_view()),
    path(L + "reservations/no-show-risk", host.NoShowRiskView.as_view()),
]
