from django.urls import path

from . import views as v

urlpatterns = [
    path("locations/<uuid:location_id>/display", v.DisplayCurrentView.as_view()),
]
