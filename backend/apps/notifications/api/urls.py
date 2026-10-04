from django.urls import path

from . import views

urlpatterns = [
    path("notifications", views.NotificationListView.as_view()),
    path("notifications/read", views.NotificationReadView.as_view()),
    path("webhooks/sms", views.InboundSmsWebhookView.as_view()),
]
