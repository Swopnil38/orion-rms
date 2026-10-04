from django.urls import path

from . import views

urlpatterns = [
    path("auth/csrf", views.CsrfView.as_view()),
    path("auth/login", views.LoginView.as_view()),
    path("auth/pin-login", views.PinLoginView.as_view()),
    path("auth/logout", views.LogoutView.as_view()),
    path("auth/session", views.SessionView.as_view()),
    path("auth/password-reset", views.PasswordResetRequestView.as_view()),
    path("auth/password-reset/confirm", views.PasswordResetConfirmView.as_view()),
    path("auth/mfa/enroll", views.MfaEnrollView.as_view()),
    path("auth/mfa/enroll/confirm", views.MfaEnrollConfirmView.as_view()),
    path("auth/mfa/verify", views.MfaVerifyView.as_view()),
    path("locations", views.LocationListView.as_view()),
    path("locations/<uuid:location_id>/approvals", views.ApprovalView.as_view()),
    path(
        "locations/<uuid:location_id>/users/<uuid:user_id>/mfa-reset",
        views.MfaResetView.as_view(),
    ),
]
