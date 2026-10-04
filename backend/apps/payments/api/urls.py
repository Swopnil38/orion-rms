from django.urls import path

from . import views as v

P = "locations/<uuid:location_id>/"
C = P + "checks/<uuid:check_id>/"

urlpatterns = [
    path(C + "payments", v.CheckPaymentsView.as_view()),
    path(C + "split", v.CheckSplitView.as_view()),
    path(C + "receipt", v.ReceiptView.as_view()),
    path(C + "receipt/email", v.ReceiptEmailView.as_view()),
    path(P + "payments/<uuid:payment_id>/cancel", v.PaymentCancelView.as_view()),
    path(P + "payments/<uuid:payment_id>/refunds", v.PaymentRefundView.as_view()),
    path(P + "payments/terminal/connection-token", v.TerminalTokenView.as_view()),
    path(P + "house-accounts", v.HouseAccountListView.as_view()),
    path(P + "house-accounts/<uuid:account_id>", v.HouseAccountDetailView.as_view()),
    path(P + "house-accounts/<uuid:account_id>/statement", v.HouseAccountStatementView.as_view()),
    path(P + "house-accounts/<uuid:account_id>/payments", v.HouseSettlementView.as_view()),
    path(P + "drawers", v.DrawerListView.as_view()),
    path(P + "drawers/<uuid:drawer_id>/open", v.DrawerOpenView.as_view()),
    path(P + "drawer-sessions", v.DrawerSessionListView.as_view()),
    path(P + "drawer-sessions/<uuid:session_id>/movements", v.DrawerMovementView.as_view()),
    path(P + "drawer-sessions/<uuid:session_id>/close", v.DrawerCloseView.as_view()),
    path("webhooks/stripe", v.StripeWebhookView.as_view()),
]
