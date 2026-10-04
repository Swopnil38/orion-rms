from django.urls import path

from . import views as v

P = "locations/<uuid:location_id>/staff/"
E = P + "employees/<int:user_id>"

urlpatterns = [
    path(P + "employees", v.EmployeeListView.as_view()),
    path(E, v.EmployeeDetailView.as_view()),
    path(E + "/wages", v.WageRateView.as_view()),
    path(E + "/certifications", v.CertificationListView.as_view()),
    path(E + "/documents", v.DocumentListView.as_view()),
    path(P + "certifications/<uuid:cert_id>", v.CertificationDetailView.as_view()),
    path(P + "documents/<uuid:document_id>", v.DocumentDetailView.as_view()),
    path(P + "labor-settings", v.LaborSettingsView.as_view()),
    path(P + "me", v.MeView.as_view()),
    path(P + "me/availability", v.MyAvailabilityView.as_view()),
    path(P + "time-off", v.TimeOffListView.as_view()),
    path(P + "time-off/<uuid:request_id>/decide", v.TimeOffDecisionView.as_view()),
    path(P + "time-off/<uuid:request_id>/cancel", v.TimeOffCancelView.as_view()),
    path(P + "schedule", v.ScheduleView.as_view()),
    path(P + "schedule/copy", v.ScheduleCopyView.as_view(), {"action": "copy"}),
    path(P + "schedule/forecast", v.ScheduleForecastView.as_view(), {"action": "forecast"}),
    path(P + "schedule/publish", v.ScheduleActionView.as_view(), {"action": "publish"}),
    path(P + "schedule/apply-templates", v.ScheduleActionView.as_view(), {"action": "templates"}),
    path(P + "shifts", v.ShiftListView.as_view()),
    path(P + "shifts/<uuid:shift_id>", v.ShiftDetailView.as_view()),
    path(P + "shifts/<uuid:shift_id>/offer", v.ShiftOfferView.as_view(), {"action": "offer"}),
    path(P + "shifts/<uuid:shift_id>/claim", v.ShiftOfferView.as_view(), {"action": "claim"}),
    path(P + "templates", v.TemplateListView.as_view()),
    path(P + "templates/<uuid:template_id>", v.TemplateDetailView.as_view()),
    path(P + "swaps", v.SwapListView.as_view()),
    path(P + "swaps/<uuid:swap_id>/claim", v.SwapNoBodyActionView.as_view(), {"action": "claim"}),
    path(P + "swaps/<uuid:swap_id>/cancel", v.SwapNoBodyActionView.as_view(), {"action": "cancel"}),
    path(P + "swaps/<uuid:swap_id>/decide", v.SwapActionView.as_view(), {"action": "decide"}),
    path(P + "clock", v.ClockView.as_view()),
    path(P + "time-entries", v.TimeEntryListView.as_view()),
    path(P + "time-entries/<uuid:entry_id>", v.TimeEntryDetailView.as_view()),
    path(P + "timesheet", v.TimesheetView.as_view()),
]
