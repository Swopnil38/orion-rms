from django.urls import path

from . import views as v

P = "locations/<uuid:location_id>/"
C = P + "checks/<uuid:check_id>"

urlpatterns = [
    path(P + "checks", v.CheckListView.as_view()),
    path(C, v.CheckDetailView.as_view()),
    path(C + "/items", v.CheckItemsView.as_view()),
    path(C + "/items/<uuid:item_id>", v.CheckItemDetailView.as_view()),
    path(C + "/items/<uuid:item_id>/void", v.CheckItemVoidView.as_view()),
    path(C + "/send", v.CheckSendView.as_view()),
    path(C + "/courses", v.CheckCourseView.as_view()),
    path(C + "/discounts", v.CheckDiscountsView.as_view()),
    path(C + "/discounts/<uuid:applied_id>", v.CheckDiscountDetailView.as_view()),
    path(C + "/transfer", v.CheckTransferView.as_view()),
    path(C + "/merge", v.CheckMergeView.as_view()),
    path(C + "/server", v.CheckServerView.as_view()),
    path(C + "/actions", v.CheckActionView.as_view()),
    path(P + "discounts", v.DiscountListView.as_view()),
    path(P + "discounts/<uuid:discount_id>", v.DiscountDetailView.as_view()),
    path(P + "reason-codes", v.ReasonCodeListView.as_view()),
    path(P + "reason-codes/<uuid:reason_id>", v.ReasonCodeDetailView.as_view()),
    path(P + "orders/settings", v.OrderSettingsView.as_view()),
]
