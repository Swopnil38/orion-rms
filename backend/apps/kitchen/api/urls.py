from django.urls import path

from . import views as v

P = "locations/<uuid:location_id>/kitchen/"
T = P + "tickets/<uuid:ticket_id>/"
TI = P + "ticket-items/<uuid:item_id>/"

urlpatterns = [
    path(P + "stations", v.StationListView.as_view()),
    path(P + "stations/<uuid:station_id>", v.StationDetailView.as_view()),
    path(P + "stations/<uuid:station_id>/board", v.StationBoardView.as_view()),
    path(P + "stations/<uuid:station_id>/all-day", v.StationAllDayView.as_view()),
    path(P + "stations/<uuid:station_id>/recall", v.StationRecallView.as_view()),
    path(P + "counter-orders", v.CounterOrdersView.as_view()),
    path(P + "counter-orders/<uuid:check_id>/collect", v.CounterOrderCollectView.as_view()),
    path(T + "start", v.TicketActionView.as_view(), {"action": "start"}),
    path(T + "bump", v.TicketActionView.as_view(), {"action": "bump"}),
    path(TI + "bump", v.TicketItemActionView.as_view(), {"action": "bump"}),
    path(
        TI + "acknowledge-allergy",
        v.TicketItemActionView.as_view(),
        {"action": "acknowledge-allergy"},
    ),
]
