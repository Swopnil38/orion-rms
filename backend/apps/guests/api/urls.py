from django.urls import path

from . import views

P = "locations/<uuid:location_id>/guests"

urlpatterns = [
    path(P, views.GuestListView.as_view()),
    path(P + "/<uuid:guest_id>", views.GuestDetailView.as_view()),
    path(P + "/<uuid:guest_id>/export", views.GuestExportView.as_view()),
    path(P + "/<uuid:guest_id>/anonymize", views.GuestAnonymizeView.as_view()),
]
