from django.urls import path

from . import views as v

P = "locations/<uuid:location_id>/partners/"
G = "partners/google-reserve/<str:store_id>/"

urlpatterns = [
    # Manager screens
    path(P + "connections", v.ConnectionListView.as_view()),
    path(P + "connections/<uuid:connection_id>", v.ConnectionDetailView.as_view()),
    path(P + "connections/<uuid:connection_id>/sync", v.ConnectionSyncView.as_view()),
    path(P + "mappings", v.MappingListView.as_view()),
    path(P + "mappings/<uuid:mapping_id>", v.MappingDetailView.as_view()),
    path(P + "delivery-orders", v.DeliveryOrderListView.as_view()),
    path(P + "delivery-orders/<uuid:order_id>", v.DeliveryOrderDetailView.as_view()),
    path(P + "delivery-orders/<uuid:order_id>/actions", v.DeliveryOrderActionView.as_view()),
    path(P + "jobs", v.JobListView.as_view()),
    path(P + "jobs/<uuid:job_id>/retry", v.JobRetryView.as_view()),
    path(P + "google-bookings", v.GoogleBookingListView.as_view()),
    # Public, signed (permission marker SIGNED_PARTNER)
    path("webhooks/delivery/<str:provider>/<str:store_id>", v.DeliveryWebhookView.as_view()),
    path(G + "availability", v.GoogleAvailabilityView.as_view()),
    path(G + "bookings", v.GoogleBookingCreateView.as_view()),
    path(G + "bookings/<str:booking_id>", v.GoogleBookingDetailView.as_view()),
    path(G + "bookings/<str:booking_id>/cancel", v.GoogleBookingCancelView.as_view()),
    path(G + "feed", v.GoogleFeedView.as_view()),
]
