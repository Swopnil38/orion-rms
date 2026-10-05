from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.core.api.views import healthz, readyz

api_v1 = [
    path("", include("apps.accounts.api.urls")),
    path("", include("apps.tenancy.api.urls")),
    path("", include("apps.notifications.api.urls")),
    path("", include("apps.menu.api.urls")),
    path("", include("apps.inventory.api.urls")),
    path("", include("apps.guests.api.urls")),
    path("", include("apps.floor.api.urls")),
    path("", include("apps.orders.api.urls")),
    path("", include("apps.payments.api.urls")),
    path("", include("apps.kitchen.api.urls")),
    path("", include("apps.engagement.api.urls")),
    path("", include("apps.display.api.urls")),
    path("", include("apps.partners.api.urls")),
    path("", include("apps.printing.api.urls")),
    path("", include("apps.staff.api.urls")),
    path("", include("apps.audit.api.urls")),
    path("", include("apps.reporting.api.urls")),
    path("", include("apps.intelligence.api.urls")),
    path("", include("apps.finance.api.urls")),
    path("", include("apps.assistant.api.urls")),
    path("", include("apps.public.api.urls")),
    path("", include("apps.publicapi.api.urls")),
    path("", include("apps.accounting.api.urls")),
]

urlpatterns = [
    path("healthz", healthz),
    path("readyz", readyz),
    path("api/v1/", include(api_v1)),
    path("admin/", admin.site.urls),
]

if settings.DEBUG:
    urlpatterns += [
        path("api/schema", SpectacularAPIView.as_view(), name="schema"),
        path("api/docs", SpectacularSwaggerView.as_view(url_name="schema")),
    ]
