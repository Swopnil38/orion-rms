from django.urls import path

from . import views as v

P = "locations/<uuid:location_id>/"

urlpatterns = [
    path(P + "floor", v.FloorView.as_view()),
    path(P + "floor/plans", v.FloorPlanListView.as_view()),
    path(P + "floor/plans/<uuid:plan_id>", v.FloorPlanDetailView.as_view()),
    path(P + "floor/plans/<uuid:plan_id>/layout", v.FloorPlanLayoutView.as_view()),
    path(P + "floor/sections", v.SectionListView.as_view()),
    path(P + "floor/sections/<uuid:section_id>", v.SectionDetailView.as_view()),
    path(P + "floor/seatings", v.SeatingListView.as_view()),
    path(P + "floor/seatings/<uuid:seating_id>", v.SeatingDetailView.as_view()),
    path(P + "floor/seatings/<uuid:seating_id>/clear", v.SeatingClearView.as_view()),
    path(P + "floor/tables/<uuid:table_id>/clean", v.TableCleanView.as_view()),
    path(P + "reservations", v.ReservationListView.as_view()),
    path(P + "reservations/availability", v.ReservationAvailabilityView.as_view()),
    path(P + "reservations/settings", v.ReservationSettingsView.as_view()),
    path(P + "reservations/<uuid:reservation_id>", v.ReservationDetailView.as_view()),
    path(P + "reservations/<uuid:reservation_id>/actions", v.ReservationActionView.as_view()),
    path(P + "waitlist", v.WaitlistView.as_view()),
    path(P + "waitlist/<uuid:entry_id>/actions", v.WaitlistActionView.as_view()),
]
