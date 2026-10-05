from __future__ import annotations

import json
from typing import Any

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts import permissions as perms
from apps.core import errors
from apps.core.access import SIGNED_PARTNER
from apps.core.api.base import LocationAPIView
from apps.integrations import registry, signing
from apps.integrations import services as integrations
from apps.integrations.delivery import Credentials
from apps.integrations.delivery.base import AggregatorAdapter

from .. import google, selectors, services
from ..models import DELIVERY_PROVIDERS, PartnerConnection, Provider
from . import serializers as s

VIEW = perms.PARTNERS_VIEW
OPERATE = perms.PARTNERS_OPERATE
MANAGE = perms.PARTNERS_MANAGE


# --- Manager screens (location scoped) -----------------------------------------------------------


class PartnersBase(LocationAPIView):
    @property
    def money_context(self) -> dict[str, Any]:
        return {"currency": self.location.currency}

    def connection_body(self, connection: PartnerConnection) -> dict[str, Any]:
        return dict(s.PartnerConnectionSerializer(connection).data)


class ConnectionListView(PartnersBase):
    required_permissions = {"get": VIEW, "post": MANAGE}

    @extend_schema(
        responses=s.PartnerConnectionSerializer(many=True), operation_id="partners_connections_list"
    )
    def get(self, request: Request, location_id: str) -> Response:
        return Response(
            s.PartnerConnectionSerializer(selectors.connections(self.location), many=True).data
        )

    @extend_schema(
        request=s.ConnectionCreateSerializer,
        responses={201: s.PartnerConnectionSerializer},
        operation_id="partners_connections_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.ConnectionCreateSerializer)
        if data["provider"] == Provider.GOOGLE_RESERVE:
            data["options"] = google.validate_options(data["options"])
        connection = services.create_connection(location=self.location, actor=self.actor, **data)
        return Response(self.connection_body(connection), status=status.HTTP_201_CREATED)


class ConnectionDetailView(PartnersBase):
    required_permissions = {"get": VIEW, "patch": MANAGE}

    @extend_schema(
        responses=s.PartnerConnectionSerializer, operation_id="partners_connections_retrieve"
    )
    def get(self, request: Request, location_id: str, connection_id: str) -> Response:
        return Response(
            self.connection_body(selectors.get_connection(self.location, connection_id))
        )

    @extend_schema(
        request=s.ConnectionUpdateSerializer,
        responses=s.PartnerConnectionSerializer,
        operation_id="partners_connections_update",
    )
    def patch(self, request: Request, location_id: str, connection_id: str) -> Response:
        connection = selectors.get_connection(self.location, connection_id)
        data = self.validated(s.ConnectionUpdateSerializer, partial=True)
        credentials = data.pop("credentials", None)
        if "options" in data and connection.provider == Provider.GOOGLE_RESERVE:
            data["options"] = google.validate_options(data["options"])
        connection = services.update_connection(
            connection=connection, data=data, credentials=credentials, actor=self.actor
        )
        return Response(self.connection_body(connection))


class ConnectionSyncView(PartnersBase):
    """Queue a menu push (delivery) or a reservation feed upload (Google)."""

    required_permissions = {"post": MANAGE}

    @extend_schema(
        request=None, responses={202: s.JobSerializer}, operation_id="partners_connections_sync"
    )
    def post(self, request: Request, location_id: str, connection_id: str) -> Response:
        connection = selectors.get_connection(self.location, connection_id)
        if connection.provider == Provider.GOOGLE_RESERVE:
            google.request_feed(connection=connection)
            job = selectors.jobs(self.location).filter(connection=connection, kind="feed").first()
        else:
            job = services.sync_menu(connection=connection, actor=self.actor)
        return Response(s.JobSerializer(job).data, status=status.HTTP_202_ACCEPTED)


class MappingListView(PartnersBase):
    required_permissions = {"get": VIEW}

    @extend_schema(
        parameters=[OpenApiParameter("unmapped", bool, required=False)],
        responses=s.MappingSerializer(many=True),
        operation_id="partners_mappings_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        unmapped = request.query_params.get("unmapped") in ("1", "true", "True")
        rows = selectors.location_mappings(self.location, unmapped_only=unmapped)
        return Response(s.MappingSerializer(rows, many=True).data)


class MappingDetailView(PartnersBase):
    required_permissions = {"patch": OPERATE}

    @extend_schema(
        request=s.MappingWriteSerializer,
        responses=s.MappingSerializer,
        operation_id="partners_mappings_update",
    )
    def patch(self, request: Request, location_id: str, mapping_id: str) -> Response:
        mapping = selectors.get_mapping(self.location, mapping_id)
        data = self.validated(s.MappingWriteSerializer)
        services.set_mapping(
            location=self.location,
            mapping=mapping,
            item_id=data.get("item_id"),
            option_id=data.get("option_id"),
            actor=self.actor,
        )
        return Response(s.MappingSerializer(selectors.get_mapping(self.location, mapping_id)).data)


class DeliveryOrderListView(PartnersBase):
    required_permissions = {"get": VIEW}

    @extend_schema(
        parameters=[OpenApiParameter("status", str, required=False)],
        responses=s.DeliveryOrderSerializer(many=True),
        operation_id="partners_delivery_orders_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        rows = selectors.delivery_orders(self.location, status=request.query_params.get("status"))
        return Response(
            s.DeliveryOrderSerializer(rows[:100], many=True, context=self.money_context).data
        )


class DeliveryOrderDetailView(PartnersBase):
    required_permissions = {"get": VIEW}

    @extend_schema(
        responses=s.DeliveryOrderSerializer, operation_id="partners_delivery_orders_retrieve"
    )
    def get(self, request: Request, location_id: str, order_id: str) -> Response:
        order = selectors.get_delivery_order(self.location, order_id)
        return Response(s.DeliveryOrderSerializer(order, context=self.money_context).data)


class DeliveryOrderActionView(PartnersBase):
    required_permissions = {"post": OPERATE}
    idempotency_required = True

    @extend_schema(
        request=s.DeliveryActionSerializer,
        responses=s.DeliveryOrderSerializer,
        operation_id="partners_delivery_orders_action",
    )
    def post(self, request: Request, location_id: str, order_id: str) -> Response:
        order = selectors.get_delivery_order(self.location, order_id)
        data = self.validated(s.DeliveryActionSerializer)
        action = data["action"]
        if action == "accept":
            services.accept_order(order=order, actor=self.actor)
        elif action == "reject":
            services.reject_order(order=order, actor=self.actor, reason=data["reason"])
        else:
            services.set_order_status(order=order, status=action, actor=self.actor)
        order = selectors.get_delivery_order(self.location, order_id)
        return Response(s.DeliveryOrderSerializer(order, context=self.money_context).data)


class JobListView(PartnersBase):
    """The failure queue: calls to partners that are waiting to retry or gave up."""

    required_permissions = {"get": VIEW}

    @extend_schema(
        parameters=[OpenApiParameter("status", str, required=False)],
        responses=s.JobSerializer(many=True),
        operation_id="partners_jobs_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        rows = selectors.jobs(self.location, status=request.query_params.get("status"))
        return Response(s.JobSerializer(rows[:100], many=True).data)


class JobRetryView(PartnersBase):
    required_permissions = {"post": OPERATE}

    @extend_schema(request=None, responses=s.JobSerializer, operation_id="partners_jobs_retry")
    def post(self, request: Request, location_id: str, job_id: str) -> Response:
        job = selectors.get_job(self.location, job_id)
        job = services.retry_job(job=job, actor=self.actor)
        return Response(s.JobSerializer(job).data)


class GoogleBookingListView(PartnersBase):
    required_permissions = {"get": VIEW}

    @extend_schema(
        responses=s.GoogleBookingSerializer(many=True), operation_id="partners_google_bookings_list"
    )
    def get(self, request: Request, location_id: str) -> Response:
        return Response(
            s.GoogleBookingSerializer(
                selectors.google_bookings(self.location)[:100], many=True
            ).data
        )


# --- Public signed endpoints ---------------------------------------------------------------------


def unauthorized() -> Response:
    """One answer for an unknown store, a bad signature, a stale timestamp and a replayed nonce,
    so a caller learns nothing about which stores exist."""
    return Response(
        errors.error_body("invalid_signature", "Invalid signature."),
        status=status.HTTP_401_UNAUTHORIZED,
    )


def _json_body(raw: bytes) -> dict[str, Any]:
    try:
        data = json.loads(raw or b"{}")
    except ValueError:
        raise errors.ValidationError("The request body is not valid JSON.") from None
    if not isinstance(data, dict):
        raise errors.ValidationError("The request body must be a JSON object.")
    return data


class SignedPartnerView(APIView):
    """Base for tenant-less partner URLs. Permission marker ``SIGNED_PARTNER``: no session, no
    CSRF; every method must authenticate the request signature with the connection's secret."""

    authentication_classes: list[type] = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "webhook"


class DeliveryWebhookView(SignedPartnerView):
    """Inbound Uber Eats / DoorDash events (INT-07): verify, store once per provider event id
    (namespaced per connection), then inject or update the order."""

    required_permissions = {"post": SIGNED_PARTNER}

    @extend_schema(exclude=True)
    def post(self, request: Request, provider: str, store_id: str) -> Response:
        raw = request.body
        if provider not in DELIVERY_PROVIDERS:
            return unauthorized()
        connection = selectors.connection_by_store(provider, store_id)
        if connection is None:
            return unauthorized()
        adapter: AggregatorAdapter = registry.delivery(provider)
        credentials: Credentials = services.credentials_for(connection)
        if not adapter.verify_webhook(
            credentials=credentials,
            method="POST",
            path=request.path,
            body=raw,
            headers=request.headers,
        ):
            return unauthorized()
        payload = _json_body(raw)
        try:
            event = adapter.parse_event(payload)
        except ValueError:
            raise errors.ValidationError("Malformed event.") from None
        # No customer data in the event log: the order itself is stored on DeliveryOrder.
        row_id, _created = integrations.store_webhook_event(
            provider="delivery",
            event_id=f"{connection.id}:{event.event_id}"[:128],
            event_type=event.kind,
            payload={
                "event_id": event.event_id,
                "type": event.kind,
                "order_id": event.external_order_id,
            },
        )
        _, done = integrations.webhook_payload(row_id)
        if done:
            return Response({"received": True, "duplicate": True})
        try:
            if event.kind == "order.created" and event.order is not None:
                services.ingest_order(connection=connection, parsed=event.order)
            elif event.kind == "order.canceled":
                services.provider_canceled(
                    connection=connection, external_order_id=event.external_order_id
                )
        except Exception as exc:
            integrations.mark_webhook_processed(row_id, error=repr(exc))
            raise
        integrations.mark_webhook_processed(row_id)
        return Response({"received": True, "duplicate": False})


class GoogleSignedView(SignedPartnerView):
    """Booking-server style endpoints for Reserve with Google (INT-09)."""

    required_permissions = {
        "get": SIGNED_PARTNER,
        "post": SIGNED_PARTNER,
        "patch": SIGNED_PARTNER,
    }

    def authenticate(self, request: Request, store_id: str) -> PartnerConnection | None:
        raw = request.body
        connection = selectors.connection_by_store(Provider.GOOGLE_RESERVE, store_id)
        if connection is None:
            return None
        try:
            verified = registry.google_reserve().verify_request(
                secret=services.credentials_for(connection).webhook_secret,
                method=request.method or "",
                path=request.path,
                body=raw,
                headers=request.headers,
            )
        except signing.SignatureError:
            return None
        if not services.claim_nonce(connection=connection, nonce=verified.nonce):
            return None  # replay of an already accepted request
        return connection

    def body(self, request: Request) -> dict[str, Any]:
        return _json_body(request.body)


class GoogleAvailabilityView(GoogleSignedView):
    required_permissions = {"post": SIGNED_PARTNER}

    @extend_schema(exclude=True)
    def post(self, request: Request, store_id: str) -> Response:
        connection = self.authenticate(request, store_id)
        if connection is None:
            return unauthorized()
        ser = s.GoogleAvailabilityRequestSerializer(data=self.body(request))
        ser.is_valid(raise_exception=True)
        slots = google.availability(
            connection=connection,
            day=ser.validated_data["date"],
            party_size=ser.validated_data["party_size"],
        )
        return Response({"slots": slots})


class GoogleBookingCreateView(GoogleSignedView):
    required_permissions = {"post": SIGNED_PARTNER}

    @extend_schema(exclude=True)
    def post(self, request: Request, store_id: str) -> Response:
        connection = self.authenticate(request, store_id)
        if connection is None:
            return unauthorized()
        ser = s.GoogleBookingCreateSerializer(data=self.body(request))
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        booking, created = google.create_booking(
            connection=connection,
            idempotency_token=d["idempotency_token"],
            starts_at=d["starts_at"],
            party_size=d["party_size"],
            guest_name=d["user"]["name"],
            guest_phone=d["user"]["phone"],
            guest_email=d["user"]["email"],
            notes=d["notes"],
        )
        return Response(
            google.booking_body(booking),
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class GoogleBookingDetailView(GoogleSignedView):
    required_permissions = {"get": SIGNED_PARTNER, "patch": SIGNED_PARTNER}

    @extend_schema(exclude=True)
    def get(self, request: Request, store_id: str, booking_id: str) -> Response:
        connection = self.authenticate(request, store_id)
        if connection is None:
            return unauthorized()
        booking = google.get_booking(connection=connection, booking_id=booking_id)
        return Response(google.booking_body(booking))

    @extend_schema(exclude=True)
    def patch(self, request: Request, store_id: str, booking_id: str) -> Response:
        connection = self.authenticate(request, store_id)
        if connection is None:
            return unauthorized()
        ser = s.GoogleBookingUpdateSerializer(data=self.body(request))
        ser.is_valid(raise_exception=True)
        booking = google.modify_booking(
            connection=connection,
            booking_id=booking_id,
            starts_at=ser.validated_data.get("starts_at"),
            party_size=ser.validated_data.get("party_size"),
        )
        return Response(google.booking_body(booking))


class GoogleBookingCancelView(GoogleSignedView):
    required_permissions = {"post": SIGNED_PARTNER}

    @extend_schema(exclude=True)
    def post(self, request: Request, store_id: str, booking_id: str) -> Response:
        connection = self.authenticate(request, store_id)
        if connection is None:
            return unauthorized()
        booking = google.cancel_booking(connection=connection, booking_id=booking_id)
        return Response(google.booking_body(booking))


class GoogleFeedView(GoogleSignedView):
    required_permissions = {"get": SIGNED_PARTNER}

    @extend_schema(exclude=True)
    def get(self, request: Request, store_id: str) -> Response:
        connection = self.authenticate(request, store_id)
        if connection is None:
            return unauthorized()
        return Response(google.generate_feed(connection=connection))
