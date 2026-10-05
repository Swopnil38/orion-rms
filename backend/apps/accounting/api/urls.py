from django.urls import path

from . import views as v

P = "locations/<uuid:location_id>/accounting/"

urlpatterns = [
    path(P + "connection", v.ConnectionView.as_view()),
    path(P + "authorize-url", v.AuthorizeUrlView.as_view()),
    path(P + "accounts", v.AccountsView.as_view()),
    path(P + "mapping", v.MappingView.as_view()),
    path(P + "journal-preview", v.JournalPreviewView.as_view()),
    path(P + "syncs", v.SyncListView.as_view()),
    path(P + "syncs/<uuid:sync_id>", v.SyncDetailView.as_view()),
    path(P + "syncs/<uuid:sync_id>/retry", v.SyncRetryView.as_view()),
    path(P + "reconciliation", v.ReconciliationView.as_view()),
]
