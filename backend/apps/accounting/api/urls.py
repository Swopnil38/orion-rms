from django.urls import path

from . import ledger_views as lv
from . import views as v

P = "locations/<uuid:location_id>/accounting/"
L = P + "ledger/"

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
    # In-house ledger (FIN-06)
    path(L + "accounts", lv.LedgerAccountsView.as_view()),
    path(L + "accounts/<uuid:account_id>", lv.LedgerAccountDetailView.as_view()),
    path(L + "entries", lv.LedgerEntriesView.as_view()),
    path(L + "entries/<uuid:entry_id>", lv.LedgerEntryDetailView.as_view()),
    path(L + "entries/<uuid:entry_id>/reverse", lv.LedgerEntryReverseView.as_view()),
    path(L + "post-day", lv.LedgerPostDayView.as_view()),
    path(L + "periods", lv.LedgerPeriodView.as_view()),
    path(L + "periods/lock", lv.LedgerPeriodLockView.as_view()),
    path(L + "periods/unlock", lv.LedgerPeriodUnlockView.as_view()),
    path(L + "reports/trial-balance", lv.LedgerTrialBalanceView.as_view()),
    path(L + "reports/profit-loss", lv.LedgerProfitLossView.as_view()),
    path(L + "reports/balance-sheet", lv.LedgerBalanceSheetView.as_view()),
    path(L + "reports/general-ledger", lv.LedgerGeneralLedgerView.as_view()),
]
