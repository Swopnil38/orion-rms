from django.urls import path

from .views import AuditLogView

urlpatterns = [
    path("locations/<uuid:location_id>/audit", AuditLogView.as_view()),
]
