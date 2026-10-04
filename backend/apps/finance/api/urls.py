from django.urls import path

from . import views as v

P = "locations/<uuid:location_id>/"

urlpatterns = [
    path(P + "expenses", v.ExpenseListView.as_view()),
    path(P + "expenses/<uuid:expense_id>", v.ExpenseDetailView.as_view()),
    path(P + "reports/pnl", v.PnLView.as_view()),
    path("org/pnl", v.OrgPnLView.as_view()),
    path("org/overview", v.OrgOverviewView.as_view()),
]
