"""Key and webhook management (owner only, ``api.manage``) and the public REST API (INT-10)."""

from __future__ import annotations

from datetime import date
from typing import Any

from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import API_MANAGE
from apps.core import errors
from apps.core.access import PUBLIC
from apps.core.api.base import LocationAPIView
from apps.core.time import business_day

from .. import selectors, services
from . import serializers as s

# --- Key and webhook management ------------------------------------------------------------------


def _key_row(key: Any) -> dict[str, Any]:
    return {
        "id": key.id,
        "name": key.name,
        "prefix": key.prefix,
        "scopes": key.scopes,
        "rate_limit_per_minute": key.rate_limit_per_minute,
        "expires_at": key.expires_at,
        "last_used_at": key.last_used_at,
        "revoked_at": key.revoked_at,
        "created_at": key.created_at,
    }


class ApiKeyListView(LocationAPIView):
    """API keys belong to the organization; any of its locations reaches them."""

    required_permissions = {"get": API_MANAGE, "post": API_MANAGE}
    idempotency_exempt = True  # the response carries the one-time plaintext key

    @extend_schema(responses=s.ApiKeySerializer(many=True), operation_id="api_keys_list")
    def get(self, request: Request, location_id: str) -> Response:
        rows = [_key_row(k) for k in selectors.api_keys(self.organization)[:200]]
        return Response(s.ApiKeySerializer(rows, many=True).data)

    @extend_schema(
        request=s.ApiKeyWriteSerializer,
        responses={201: s.ApiKeyCreatedSerializer},
        operation_id="api_keys_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.ApiKeyWriteSerializer)
        key, plaintext = services.create_api_key(
            organization=self.organization,
            name=data["name"],
            scopes=data["scopes"],
            rate_limit_per_minute=data["rate_limit_per_minute"],
            expires_at=data.get("expires_at"),
            actor=self.actor,
        )
        response = Response(
            s.ApiKeyCreatedSerializer({**_key_row(key), "key": plaintext}).data,
            status=status.HTTP_201_CREATED,
        )
        response["Cache-Control"] = "no-store"
        return response


class ApiKeyDetailView(LocationAPIView):
    required_permissions = {"delete": API_MANAGE}

    @extend_schema(responses={204: None}, operation_id="api_keys_revoke")
    def delete(self, request: Request, location_id: str, key_id: str) -> Response:
        key = selectors.get_api_key(self.organization, key_id)
        services.revoke_api_key(key=key, actor=self.actor)
        return Response(status=status.HTTP_204_NO_CONTENT)


def _endpoint_row(e: Any) -> dict[str, Any]:
    return {
        "id": e.id,
        "url": e.url,
        "description": e.description,
        "event_types": e.event_types,
        "is_active": e.is_active,
        "disabled_reason": e.disabled_reason,
        "consecutive_failures": e.consecutive_failures,
        "created_at": e.created_at,
    }


class EndpointListView(LocationAPIView):
    required_permissions = {"get": API_MANAGE, "post": API_MANAGE}
    idempotency_exempt = True  # the response carries the one-time signing secret

    @extend_schema(responses=s.EndpointSerializer(many=True), operation_id="webhook_endpoints_list")
    def get(self, request: Request, location_id: str) -> Response:
        rows = [_endpoint_row(e) for e in selectors.endpoints(self.organization)[:200]]
        return Response(s.EndpointSerializer(rows, many=True).data)

    @extend_schema(
        request=s.EndpointWriteSerializer,
        responses={201: s.EndpointCreatedSerializer},
        operation_id="webhook_endpoints_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.EndpointWriteSerializer)
        endpoint, secret = services.create_endpoint(
            organization=self.organization,
            url=data["url"],
            event_types=data["event_types"],
            description=data.get("description", ""),
            actor=self.actor,
        )
        response = Response(
            s.EndpointCreatedSerializer({**_endpoint_row(endpoint), "secret": secret}).data,
            status=status.HTTP_201_CREATED,
        )
        response["Cache-Control"] = "no-store"
        return response


class EndpointDetailView(LocationAPIView):
    required_permissions = {"patch": API_MANAGE, "delete": API_MANAGE}

    @extend_schema(
        request=s.EndpointPatchSerializer,
        responses=s.EndpointSerializer,
        operation_id="webhook_endpoints_update",
    )
    def patch(self, request: Request, location_id: str, endpoint_id: str) -> Response:
        endpoint = selectors.get_endpoint(self.organization, endpoint_id)
        data = self.validated(s.EndpointPatchSerializer, partial=True)
        updated = services.update_endpoint(endpoint=endpoint, data=data, actor=self.actor)
        return Response(s.EndpointSerializer(_endpoint_row(updated)).data)

    @extend_schema(responses={204: None}, operation_id="webhook_endpoints_delete")
    def delete(self, request: Request, location_id: str, endpoint_id: str) -> Response:
        endpoint = selectors.get_endpoint(self.organization, endpoint_id)
        services.delete_endpoint(endpoint=endpoint, actor=self.actor)
        return Response(status=status.HTTP_204_NO_CONTENT)


class EndpointRotateSecretView(LocationAPIView):
    required_permissions = {"post": API_MANAGE}
    idempotency_exempt = True

    @extend_schema(
        request=None,
        responses=s.EndpointCreatedSerializer,
        operation_id="webhook_endpoints_rotate_secret",
    )
    def post(self, request: Request, location_id: str, endpoint_id: str) -> Response:
        endpoint = selectors.get_endpoint(self.organization, endpoint_id)
        updated, secret = services.rotate_endpoint_secret(endpoint=endpoint, actor=self.actor)
        response = Response(
            s.EndpointCreatedSerializer({**_endpoint_row(updated), "secret": secret}).data
        )
        response["Cache-Control"] = "no-store"
        return response


class EndpointTestView(LocationAPIView):
    required_permissions = {"post": API_MANAGE}

    @extend_schema(
        request=None, responses=s.DeliverySerializer, operation_id="webhook_endpoints_test"
    )
    def post(self, request: Request, location_id: str, endpoint_id: str) -> Response:
        endpoint = selectors.get_endpoint(self.organization, endpoint_id)
        delivery = services.send_test_event(endpoint=endpoint, actor=self.actor)
        return Response(s.DeliverySerializer(s.delivery_row(delivery)).data)


class DeliveryListView(LocationAPIView):
    """The delivery log: one row per event and endpoint, newest first."""

    required_permissions = {"get": API_MANAGE}

    @extend_schema(
        parameters=[
            OpenApiParameter("endpoint", OpenApiTypes.UUID, required=False),
            OpenApiParameter("status", str, required=False),
        ],
        responses=s.DeliverySerializer(many=True),
        operation_id="webhook_deliveries_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        endpoint_id = None
        if raw := request.query_params.get("endpoint"):
            endpoint_id = selectors.get_endpoint(self.organization, raw).id
        rows = selectors.deliveries(
            self.organization, endpoint_id=endpoint_id, status=request.query_params.get("status")
        )[:100]
        return Response(s.DeliverySerializer([s.delivery_row(d) for d in rows], many=True).data)


class DeliveryDetailView(LocationAPIView):
    required_permissions = {"get": API_MANAGE}

    @extend_schema(responses=s.DeliveryDetailSerializer, operation_id="webhook_deliveries_get")
    def get(self, request: Request, location_id: str, delivery_id: str) -> Response:
        delivery = selectors.get_delivery(self.organization, delivery_id)
        row = {
            **s.delivery_row(delivery),
            "payload": delivery.payload,
            "attempt_log": [
                {
                    "number": a.number,
                    "status_code": a.status_code,
                    "error": a.error,
                    "duration_ms": a.duration_ms,
                    "created_at": a.created_at,
                }
                for a in selectors.attempts_for(delivery)
            ],
        }
        return Response(s.DeliveryDetailSerializer(row).data)


class DeliveryRedeliverView(LocationAPIView):
    required_permissions = {"post": API_MANAGE}

    @extend_schema(
        request=None, responses=s.DeliverySerializer, operation_id="webhook_deliveries_redeliver"
    )
    def post(self, request: Request, location_id: str, delivery_id: str) -> Response:
        delivery = selectors.get_delivery(self.organization, delivery_id)
        sent = services.redeliver(delivery=delivery, actor=self.actor)
        return Response(s.DeliverySerializer(s.delivery_row(sent)).data)


# --- Public REST API (authenticated by API key) --------------------------------------------------

BEARER: Any = [{"bearerAuth": []}]
LOCATION_PARAM = OpenApiParameter(
    "location", OpenApiTypes.UUID, required=True, description="A location of the key's organization"
)


class ApiKeyAPIView(APIView):
    """Base for public endpoints: ``Authorization: Bearer <key>``, a scope per method and a
    per-key rate limit. No session or cookie is ever consulted."""

    authentication_classes: list[Any] = []
    required_permissions = {"get": PUBLIC}  # the key check below replaces user permissions
    required_scopes: dict[str, str | None] = {}
    _rate: tuple[int, int] | None = None
    _retry_after: int | None = None

    def perform_authentication(self, request: Request) -> None:
        header = request.headers.get("Authorization", "")
        scheme, _, raw = header.partition(" ")
        if scheme.lower() != "bearer" or not raw.strip():
            raise services.InvalidApiKey("Send your API key as 'Authorization: Bearer <key>'.")
        request.api_key = services.authenticate_key(raw.strip())  # type: ignore[attr-defined]

    def check_permissions(self, request: Request) -> None:
        super().check_permissions(request)
        scope = self.required_scopes.get((request.method or "").lower())
        key = request.api_key  # type: ignore[attr-defined]
        if scope is not None and scope not in key.scopes:
            raise services.InsufficientScope(f"This API key needs the '{scope}' scope.")

    def check_throttles(self, request: Request) -> None:
        key = request.api_key  # type: ignore[attr-defined]
        try:
            remaining, reset = services.consume_rate_limit(key)
        except errors.RateLimited as exc:
            self._retry_after = getattr(exc, "retry_after", 60)
            self._rate = (0, self._retry_after or 60)
            raise
        self._rate = (remaining, reset)
        services.touch_last_used(key)

    def finalize_response(self, request: Request, response: Response, *a: Any, **kw: Any) -> Any:
        response = super().finalize_response(request, response, *a, **kw)
        key = getattr(request, "api_key", None)
        if key is not None and self._rate is not None:
            response["X-RateLimit-Limit"] = str(key.rate_limit_per_minute)
            response["X-RateLimit-Remaining"] = str(self._rate[0])
            response["X-RateLimit-Reset"] = str(self._rate[1])
        if self._retry_after is not None:
            response["Retry-After"] = str(self._retry_after)
        response["Cache-Control"] = "no-store"
        return response

    @property
    def organization(self) -> Any:
        return self.request.api_key.organization  # type: ignore[attr-defined]


def _day(raw: str | None, field: str, default: date) -> date:
    if not raw:
        return default
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise errors.ValidationError(fields={field: ["Use YYYY-MM-DD."]}) from None


def _int(raw: str | None, field: str, default: int, *, low: int, high: int) -> int:
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise errors.ValidationError(fields={field: ["Enter a whole number."]}) from None
    if not low <= value <= high:
        raise errors.ValidationError(fields={field: [f"Use {low} to {high}."]})
    return value


class PublicLocationsView(ApiKeyAPIView):
    required_scopes = {"get": None}  # any valid key may list its organization's locations

    @extend_schema(
        responses=s.PublicLocationSerializer(many=True),
        operation_id="public_locations_list",
        auth=BEARER,
    )
    def get(self, request: Request) -> Response:
        rows = selectors.public_locations(self.organization)
        return Response(s.PublicLocationSerializer(rows, many=True).data)


class PublicMenuView(ApiKeyAPIView):
    required_scopes = {"get": "menu:read"}

    @extend_schema(
        parameters=[LOCATION_PARAM],
        responses=s.PublicMenuSerializer,
        operation_id="public_menu_get",
        auth=BEARER,
    )
    def get(self, request: Request) -> Response:
        location = selectors.location_in_org(
            self.organization, request.query_params.get("location")
        )
        return Response(
            s.PublicMenuSerializer(selectors.public_menu(location, at=timezone.now())).data
        )


class PublicChecksView(ApiKeyAPIView):
    required_scopes = {"get": "checks:read"}

    @extend_schema(
        parameters=[
            LOCATION_PARAM,
            OpenApiParameter("business_day", OpenApiTypes.DATE, required=False),
            OpenApiParameter("limit", int, required=False),
            OpenApiParameter("offset", int, required=False),
        ],
        responses=s.PublicChecksPageSerializer,
        operation_id="public_checks_list",
        auth=BEARER,
    )
    def get(self, request: Request) -> Response:
        location = selectors.location_in_org(
            self.organization, request.query_params.get("location")
        )
        params = request.query_params
        day = _day(
            params.get("business_day"), "business_day", business_day(location, timezone.now())
        )
        rows, total = selectors.public_checks(
            location,
            business_day=day,
            limit=_int(params.get("limit"), "limit", 100, low=1, high=200),
            offset=_int(params.get("offset"), "offset", 0, low=0, high=1_000_000),
        )
        return Response(
            s.PublicChecksPageSerializer(
                {"currency": location.currency, "count": total, "results": rows}
            ).data
        )


class PublicSalesView(ApiKeyAPIView):
    required_scopes = {"get": "sales:read"}

    @extend_schema(
        parameters=[
            LOCATION_PARAM,
            OpenApiParameter("start", OpenApiTypes.DATE, required=False),
            OpenApiParameter("end", OpenApiTypes.DATE, required=False),
        ],
        responses=s.PublicSalesSerializer,
        operation_id="public_sales_get",
        auth=BEARER,
    )
    def get(self, request: Request) -> Response:
        location = selectors.location_in_org(
            self.organization, request.query_params.get("location")
        )
        today = business_day(location, timezone.now())
        start = _day(request.query_params.get("start"), "start", today)
        end = _day(request.query_params.get("end"), "end", start)
        days = selectors.public_sales(location, start=start, end=end)
        return Response(s.PublicSalesSerializer({"currency": location.currency, "days": days}).data)


class PublicInventoryView(ApiKeyAPIView):
    required_scopes = {"get": "inventory:read"}

    @extend_schema(
        parameters=[LOCATION_PARAM],
        responses=s.PublicStockSerializer(many=True),
        operation_id="public_inventory_list",
        auth=BEARER,
    )
    def get(self, request: Request) -> Response:
        location = selectors.location_in_org(
            self.organization, request.query_params.get("location")
        )
        return Response(
            s.PublicStockSerializer(selectors.public_inventory(location), many=True).data
        )
