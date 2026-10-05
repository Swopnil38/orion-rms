from django.urls import path

from . import views as v

P = "locations/<uuid:location_id>/inventory/"

urlpatterns = [
    path(P + "zones", v.ZoneListView.as_view()),
    path(P + "zones/<uuid:zone_id>", v.ZoneDetailView.as_view()),
    path(P + "suppliers", v.SupplierListView.as_view()),
    path(P + "suppliers/<uuid:supplier_id>", v.SupplierDetailView.as_view()),
    path(P + "ingredients", v.IngredientListView.as_view()),
    path(P + "ingredients/<uuid:ingredient_id>", v.IngredientDetailView.as_view()),
    path(P + "ingredients/<uuid:ingredient_id>/stock", v.IngredientStockView.as_view()),
    path(P + "ingredients/<uuid:ingredient_id>/recipe", v.PrepRecipeView.as_view()),
    path(P + "items/<uuid:item_id>/recipe", v.ItemRecipeView.as_view()),
    path(P + "modifier-options/<uuid:option_id>/adjustments", v.ModifierAdjustmentView.as_view()),
    path(P + "plate-costs", v.PlateCostListView.as_view()),
    path(P + "purchase-orders", v.PurchaseOrderListView.as_view()),
    path(P + "purchase-orders/<uuid:order_id>", v.PurchaseOrderDetailView.as_view()),
    path(P + "purchase-orders/<uuid:order_id>/pdf", v.PurchaseOrderPdfView.as_view()),
    path(P + "purchase-orders/<uuid:order_id>/send", v.PurchaseOrderSendView.as_view()),
    path(P + "purchase-orders/<uuid:order_id>/cancel", v.PurchaseOrderCancelView.as_view()),
    path(P + "receipts", v.ReceiptView.as_view()),
    path(P + "counts", v.CountListView.as_view()),
    path(P + "counts/<uuid:count_id>", v.CountDetailView.as_view()),
    path(P + "counts/<uuid:count_id>/submit", v.CountSubmitView.as_view()),
    path(P + "counts/<uuid:count_id>/approve", v.CountApproveView.as_view()),
    path(P + "counts/<uuid:count_id>/discard", v.CountDiscardView.as_view()),
    path(P + "waste", v.WasteView.as_view()),
    path(P + "prep-tasks", v.PrepTaskListView.as_view()),
    path(P + "prep-tasks/<uuid:task_id>", v.PrepTaskDetailView.as_view()),
    path(P + "prep-batches", v.PrepBatchView.as_view()),
    path(P + "transfer-destinations", v.TransferDestinationsView.as_view()),
    path(P + "transfers", v.TransferListView.as_view()),
    path(P + "transfers/outgoing", v.TransferOutgoingView.as_view()),
    path(P + "transfers/incoming", v.TransferIncomingView.as_view()),
    path(P + "transfers/<uuid:transfer_id>", v.TransferDetailView.as_view()),
    path(P + "transfers/<uuid:transfer_id>/send", v.TransferSendView.as_view()),
    path(P + "transfers/<uuid:transfer_id>/receive", v.TransferReceiveView.as_view()),
    path(P + "transfers/<uuid:transfer_id>/cancel", v.TransferCancelView.as_view()),
]
