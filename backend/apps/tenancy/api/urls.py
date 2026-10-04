from django.urls import path

from . import views

urlpatterns = [
    path("locations/<uuid:location_id>", views.LocationDetailView.as_view()),
    path("locations/<uuid:location_id>/devices", views.DeviceListView.as_view()),
    path("locations/<uuid:location_id>/devices/codes", views.DeviceCodeView.as_view()),
    path(
        "locations/<uuid:location_id>/devices/<uuid:device_id>/revoke",
        views.DeviceRevokeView.as_view(),
    ),
    path("devices/register", views.DeviceRegisterView.as_view()),
    path("devices/current", views.CurrentDeviceView.as_view()),
]
