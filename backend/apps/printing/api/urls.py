from django.urls import path

from . import views as v

P = "locations/<uuid:location_id>/print/"

urlpatterns = [
    path(P + "printers", v.PrinterListView.as_view()),
    path(P + "printers/<uuid:printer_id>", v.PrinterDetailView.as_view()),
    path(P + "printers/<uuid:printer_id>/token", v.PrinterTokenView.as_view()),
    path(P + "printers/<uuid:printer_id>/test", v.PrinterTestView.as_view()),
    path(P + "jobs", v.JobListView.as_view()),
    path(P + "jobs/<uuid:job_id>/retry", v.JobRetryView.as_view()),
    path(P + "jobs/<uuid:job_id>/browser-claim", v.JobBrowserClaimView.as_view()),
    path(P + "jobs/<uuid:job_id>/browser-result", v.JobBrowserResultView.as_view()),
    path(P + "receipts", v.PrintReceiptView.as_view()),
    path(P + "chits", v.PrintChitView.as_view()),
    # The bridge (permission marker SIGNED_PARTNER: the printer's own bearer token)
    path("print-bridge/jobs", v.BridgeJobsView.as_view()),
    path("print-bridge/jobs/<str:job_id>/result", v.BridgeResultView.as_view()),
]
