from django.urls import path

from . import views as v

P = "locations/<uuid:location_id>/reports/"

urlpatterns = [
    path(P + "eod", v.EndOfDayView.as_view()),
    path(P + "eod.csv", v.EndOfDayCsvView.as_view()),
    path(P + "eod.pdf", v.EndOfDayPdfView.as_view()),
    path(P + "shift", v.ShiftReportView.as_view()),
    path(P + "dashboard", v.DashboardView.as_view()),
    path(P + "trend", v.TrendView.as_view()),
    path(P + "tips", v.TipPoolView.as_view()),
    path(P + "food-cost", v.FoodCostView.as_view()),
    path(P + "payroll.csv", v.PayrollExportView.as_view()),
]
