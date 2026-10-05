from django.urls import path

from . import views as v

PUB = "public/"
L = "locations/<uuid:location_id>/"

urlpatterns = [
    # Online booking (FOH-05): keyed by a location's public slug or a booking's signed token.
    path(PUB + "locations/<slug:slug>", v.PublicLocationView.as_view()),
    path(PUB + "locations/<slug:slug>/availability", v.PublicAvailabilityView.as_view()),
    path(PUB + "locations/<slug:slug>/menu", v.PublicLocationMenuView.as_view()),
    path(PUB + "locations/<slug:slug>/bookings", v.PublicBookView.as_view()),
    path(PUB + "bookings/<str:token>", v.PublicBookingView.as_view()),
    path(PUB + "bookings/<str:token>/cancel", v.PublicBookingCancelView.as_view()),
    path(PUB + "bookings/<str:token>/change", v.PublicBookingChangeView.as_view()),
    path(PUB + "bookings/<str:token>/deposit", v.PublicDepositSessionView.as_view()),
    path(PUB + "bookings/<str:token>/deposit/confirm", v.PublicDepositConfirmView.as_view()),
    # QR table ordering and pay (FOH-06): keyed by a table's signed token.
    path(PUB + "tables/<str:token>", v.PublicTableView.as_view()),
    path(PUB + "tables/<str:token>/menu", v.PublicMenuView.as_view()),
    path(PUB + "tables/<str:token>/orders", v.PublicTableOrdersView.as_view()),
    path(PUB + "tables/<str:token>/orders/<uuid:client_id>", v.PublicTableOrderView.as_view()),
    path(PUB + "tables/<str:token>/check", v.PublicTableCheckView.as_view()),
    path(PUB + "tables/<str:token>/payments", v.PublicTablePaymentsView.as_view()),
    path(
        PUB + "tables/<str:token>/payments/<uuid:payment_id>/confirm",
        v.PublicTablePaymentConfirmView.as_view(),
    ),
    path(
        PUB + "tables/<str:token>/payments/<uuid:payment_id>/receipt",
        v.PublicTableReceiptView.as_view(),
    ),
    path(
        PUB + "tables/<str:token>/payments/<uuid:payment_id>/receipt/email",
        v.PublicTableReceiptEmailView.as_view(),
    ),
    # Staff (signed in, location-scoped).
    path(L + "public/settings", v.PublicSettingsView.as_view()),
    path(L + "public/qr", v.TableQrListView.as_view()),
    path(L + "public/qr/rotate", v.TableQrRotateView.as_view()),
    path(L + "guest-orders", v.GuestOrderListView.as_view()),
    path(L + "guest-orders/<uuid:order_id>/confirm", v.GuestOrderConfirmView.as_view()),
    path(L + "guest-orders/<uuid:order_id>/reject", v.GuestOrderRejectView.as_view()),
]
