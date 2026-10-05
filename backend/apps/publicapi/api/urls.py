from django.urls import path

from . import views as v

P = "locations/<uuid:location_id>/"

urlpatterns = [
    # Owner: keys and webhooks
    path(P + "api-keys", v.ApiKeyListView.as_view()),
    path(P + "api-keys/<uuid:key_id>", v.ApiKeyDetailView.as_view()),
    path(P + "webhook-endpoints", v.EndpointListView.as_view()),
    path(P + "webhook-endpoints/<uuid:endpoint_id>", v.EndpointDetailView.as_view()),
    path(
        P + "webhook-endpoints/<uuid:endpoint_id>/rotate-secret",
        v.EndpointRotateSecretView.as_view(),
    ),
    path(P + "webhook-endpoints/<uuid:endpoint_id>/test", v.EndpointTestView.as_view()),
    path(P + "webhook-deliveries", v.DeliveryListView.as_view()),
    path(P + "webhook-deliveries/<uuid:delivery_id>", v.DeliveryDetailView.as_view()),
    path(P + "webhook-deliveries/<uuid:delivery_id>/redeliver", v.DeliveryRedeliverView.as_view()),
    # Public REST API, authenticated by API key
    path("public/locations", v.PublicLocationsView.as_view()),
    path("public/menu", v.PublicMenuView.as_view()),
    path("public/checks", v.PublicChecksView.as_view()),
    path("public/sales", v.PublicSalesView.as_view()),
    path("public/inventory", v.PublicInventoryView.as_view()),
]
