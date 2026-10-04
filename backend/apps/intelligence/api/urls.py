from django.urls import path

from . import views as v

P = "locations/<uuid:location_id>/alerts"

urlpatterns = [
    path(P, v.AlertFeedView.as_view()),
    path(P + "/summary", v.AlertSummaryView.as_view()),
    path(P + "/<uuid:rec_id>", v.AlertDetailView.as_view()),
    path(P + "/<uuid:rec_id>/approve", v.AlertActionView.as_view(), {"action": "approve"}),
    path(P + "/<uuid:rec_id>/dismiss", v.AlertActionView.as_view(), {"action": "dismiss"}),
    path(P + "/<uuid:rec_id>/snooze", v.AlertActionView.as_view(), {"action": "snooze"}),
    path("locations/<uuid:location_id>/forecast", v.ForecastView.as_view()),
]
