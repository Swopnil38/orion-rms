"""Public guest endpoints (no sign-in) and the staff screens that configure them.

Every ``Public*`` view here declares ``PUBLIC``, has no authentication classes (so no cookie can
act on a guest's behalf, and CSRF does not apply), is throttled, and resolves its tenant only from
the location slug or the signed token in the URL. See ``tests/test_permissions_coverage.py`` for
the allowlist that keeps it that way.
"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from django.conf import settings as django_settings
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core import errors
from apps.core.access import PUBLIC
from apps.core.api.base import LocationAPIView
from apps.floor import selectors as floor
from apps.menu import selectors as menu

from .. import selectors, services
from . import serializers as s

ORDERS_VIEW = "orders.view"
ORDERS_CREATE = "orders.create"
PUBLIC_MANAGE = "public.manage"


class PublicView(APIView):
    """Base for every unauthenticated guest endpoint."""

    authentication_classes: list[Any] = []
    public_no_csrf = True
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public"

    @staticmethod
    def remote_ip(request: Request) -> str:
        return str(request.META.get("REMOTE_ADDR", ""))


def _parse_day(raw: str | None) -> date:
    try:
        return date.fromisoformat(raw or "")
    except ValueError:
        raise errors.ValidationError(fields={"date": ["Use YYYY-MM-DD."]}) from None


# --- Online booking (FOH-05) ---


class PublicLocationView(PublicView):
    required_permissions = {"get": PUBLIC}

    @extend_schema(responses=s.PublicLocationSerializer, operation_id="public_location")
    def get(self, request: Request, slug: str) -> Response:
        config = selectors.settings_by_slug(slug)
        location = config.location
        body = {
            "slug": config.public_slug,
            "name": location.name,
            "address": location.address,
            "phone": location.phone,
            "timezone": location.timezone,
            "currency": location.currency,
            "booking": {
                "enabled": config.booking_enabled,
                "party_size_max": config.booking_party_size_max,
                "max_days_ahead": config.booking_max_days_ahead,
                "min_notice_minutes": config.booking_min_notice_minutes,
                "slot_minutes": config.booking_slot_minutes,
                "cancel_cutoff_hours": config.cancel_cutoff_hours,
                "cancellation_policy": config.cancellation_policy,
                "deposit": {
                    "per_cover": config.deposit_per_cover,
                    "min_party_size": config.deposit_min_party_size,
                    "dates": config.deposit_dates,
                },
                "captcha_required": config.require_captcha,
                "captcha_site_key": django_settings.CAPTCHA_SITE_KEY,
            },
        }
        return Response(
            s.PublicLocationSerializer(body, context={"currency": location.currency}).data
        )


class PublicAvailabilityView(PublicView):
    required_permissions = {"get": PUBLIC}

    @extend_schema(
        parameters=[
            OpenApiParameter("date", str, required=True, description="Local date, YYYY-MM-DD"),
            OpenApiParameter("party_size", int, required=True),
        ],
        responses=s.PublicAvailabilitySerializer,
        operation_id="public_availability",
    )
    def get(self, request: Request, slug: str) -> Response:
        config = services.booking_config(slug)
        day = _parse_day(request.query_params.get("date"))
        try:
            party_size = int(request.query_params.get("party_size", "0"))
        except ValueError:
            party_size = 0
        if not 1 <= party_size <= config.booking_party_size_max:
            raise errors.ValidationError(
                fields={"party_size": [f"Between 1 and {config.booking_party_size_max}."]}
            )
        now = timezone.now()
        slots = selectors.availability(config, day, party_size, now)
        deposit = selectors.deposit_amount(config, slots[0].starts_at, party_size) if slots else 0
        body = {
            "date": day,
            "party_size": party_size,
            "deposit": deposit,
            "slots": [{"starts_at": x.starts_at, "available": x.available} for x in slots],
        }
        return Response(
            s.PublicAvailabilitySerializer(
                body, context={"currency": config.location.currency}
            ).data
        )


class PublicBookView(PublicView):
    required_permissions = {"post": PUBLIC}
    throttle_scope = "public_booking"
    idempotency_required = True

    @extend_schema(
        request=s.BookInSerializer,
        responses={201: s.BookingResultSerializer},
        operation_id="public_book",
    )
    def post(self, request: Request, slug: str) -> Response:
        data = s.BookInSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        result = services.book(
            slug=slug, data=dict(data.validated_data), remote_ip=self.remote_ip(request)
        )
        managed = services.ManagedBooking(
            config=result.config,
            reservation=result.reservation,
            hold=selectors.deposit_for_reservation(result.reservation.id, result.config.location),
        )
        booking = services.booking_view(managed)
        if result.deposit is not None:
            booking["deposit"] = result.deposit
        body = {"booking": booking, "manage_token": result.token}
        return Response(
            s.BookingResultSerializer(
                body, context={"currency": result.config.location.currency}
            ).data,
            status=status.HTTP_201_CREATED,
        )


def _booking_response(view: dict[str, Any]) -> Response:
    currency = (view.get("deposit") or {}).get("currency", "USD")
    return Response(s.BookingSerializer(view, context={"currency": currency}).data)


class PublicBookingView(PublicView):
    required_permissions = {"get": PUBLIC}

    @extend_schema(responses=s.BookingSerializer, operation_id="public_booking_get")
    def get(self, request: Request, token: str) -> Response:
        return _booking_response(services.get_booking(token=token))


class PublicBookingCancelView(PublicView):
    required_permissions = {"post": PUBLIC}
    throttle_scope = "public_booking"

    @extend_schema(
        request=None, responses=s.BookingSerializer, operation_id="public_booking_cancel"
    )
    def post(self, request: Request, token: str) -> Response:
        return _booking_response(services.cancel_booking(token=token))


class PublicBookingChangeView(PublicView):
    required_permissions = {"post": PUBLIC}
    throttle_scope = "public_booking"

    @extend_schema(
        request=s.ModifyBookingInSerializer,
        responses=s.BookingResultSerializer,
        operation_id="public_booking_change",
    )
    def post(self, request: Request, token: str) -> Response:
        data = s.ModifyBookingInSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        result = services.modify_booking(token=token, data=dict(data.validated_data))
        managed = services.ManagedBooking(
            config=result.config,
            reservation=result.reservation,
            hold=selectors.deposit_for_reservation(result.reservation.id, result.config.location),
        )
        view = services.booking_view(managed)
        return Response(
            s.BookingResultSerializer(
                {"booking": view, "manage_token": result.token},
                context={"currency": result.config.location.currency},
            ).data
        )


class PublicDepositSessionView(PublicView):
    required_permissions = {"post": PUBLIC}
    throttle_scope = "public_pay"

    @extend_schema(
        request=None, responses=s.DepositSerializer, operation_id="public_deposit_session"
    )
    def post(self, request: Request, token: str) -> Response:
        body = services.deposit_session(token=token)
        return Response(s.DepositSerializer(body, context={"currency": body["currency"]}).data)


class PublicDepositConfirmView(PublicView):
    required_permissions = {"post": PUBLIC}
    throttle_scope = "public_pay"

    @extend_schema(
        request=None, responses=s.BookingSerializer, operation_id="public_deposit_confirm"
    )
    def post(self, request: Request, token: str) -> Response:
        return _booking_response(services.confirm_deposit(token=token))


# --- QR table ordering and pay (FOH-06) ---


def _csv(raw: str | None, allowed: list[str], name: str) -> set[str]:
    values = {v.strip() for v in (raw or "").split(",") if v.strip()}
    unknown = values - set(allowed)
    if unknown:
        raise errors.ValidationError(fields={name: [f"Unknown: {', '.join(sorted(unknown))}."]})
    return values


class PublicMenuView(PublicView):
    """The guest menu. ``allergens`` hides items containing any of them; ``dietary`` keeps only
    items carrying all of those tags."""

    required_permissions = {"get": PUBLIC}

    @extend_schema(
        parameters=[
            OpenApiParameter("allergens", str, description="Comma-separated allergens to avoid"),
            OpenApiParameter("dietary", str, description="Comma-separated dietary tags to require"),
        ],
        responses=s.PublicMenuSerializer,
        operation_id="public_table_menu",
    )
    def get(self, request: Request, token: str) -> Response:
        body = services.table_menu(
            token=token,
            exclude_allergens=_csv(
                request.query_params.get("allergens"), menu.allergen_keys(), "allergens"
            ),
            dietary=_csv(request.query_params.get("dietary"), menu.dietary_keys(), "dietary"),
        )
        return Response(s.PublicMenuSerializer(body, context={"currency": body["currency"]}).data)


class PublicLocationMenuView(PublicView):
    """The same menu for a location's public page (read-only, no table needed)."""

    required_permissions = {"get": PUBLIC}

    @extend_schema(
        parameters=[
            OpenApiParameter("allergens", str, description="Comma-separated allergens to avoid"),
            OpenApiParameter("dietary", str, description="Comma-separated dietary tags to require"),
        ],
        responses=s.PublicMenuSerializer,
        operation_id="public_location_menu",
    )
    def get(self, request: Request, slug: str) -> Response:
        config = selectors.settings_by_slug(slug)
        body = {
            "location_name": config.location.name,
            **selectors.public_menu(
                config.location,
                at=timezone.now(),
                exclude_allergens=_csv(
                    request.query_params.get("allergens"), menu.allergen_keys(), "allergens"
                ),
                dietary=_csv(request.query_params.get("dietary"), menu.dietary_keys(), "dietary"),
            ),
        }
        return Response(s.PublicMenuSerializer(body, context={"currency": body["currency"]}).data)


class PublicTableView(PublicView):
    required_permissions = {"get": PUBLIC}

    @extend_schema(responses=s.TableInfoSerializer, operation_id="public_table")
    def get(self, request: Request, token: str) -> Response:
        body = services.table_info(token=token)
        return Response(s.TableInfoSerializer(body).data)


class PublicTableOrdersView(PublicView):
    required_permissions = {"post": PUBLIC}
    throttle_scope = "public_order"
    idempotency_required = True

    @extend_schema(
        request=s.CartSerializer,
        responses={201: s.GuestOrderSerializer},
        operation_id="public_table_order",
    )
    def post(self, request: Request, token: str) -> Response:
        data = s.CartSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        order = services.place_guest_order(
            token=token,
            client_id=data.validated_data["client_id"],
            lines=[dict(line) for line in data.validated_data["items"]],
            note=data.validated_data["note"],
        )
        return Response(s.GuestOrderSerializer(order).data, status=status.HTTP_201_CREATED)


class PublicTableOrderView(PublicView):
    required_permissions = {"get": PUBLIC}

    @extend_schema(responses=s.GuestOrderSerializer, operation_id="public_table_order_get")
    def get(self, request: Request, token: str, client_id: UUID) -> Response:
        return Response(
            s.GuestOrderSerializer(
                services.guest_order_status(token=token, client_id=client_id)
            ).data
        )


class PublicTableCheckView(PublicView):
    required_permissions = {"get": PUBLIC}

    @extend_schema(responses=s.TableCheckSerializer, operation_id="public_table_check")
    def get(self, request: Request, token: str) -> Response:
        body = services.table_check(token=token)
        return Response(s.TableCheckSerializer(body, context={"currency": body["currency"]}).data)


class PublicTablePaymentsView(PublicView):
    required_permissions = {"post": PUBLIC}
    throttle_scope = "public_pay"
    idempotency_required = True

    @extend_schema(
        request=s.GuestPaymentInSerializer,
        responses={201: s.GuestPaymentSerializer},
        operation_id="public_table_payment_start",
    )
    def post(self, request: Request, token: str) -> Response:
        data = s.GuestPaymentInSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        body = services.start_guest_payment(
            token=token,
            client_id=v["client_id"],
            amount=v.get("amount"),
            ways=v.get("ways"),
            tip=v.get("tip", 0),
        )
        return Response(
            s.GuestPaymentSerializer(body, context={"currency": body["currency"]}).data,
            status=status.HTTP_201_CREATED,
        )


class PublicTablePaymentConfirmView(PublicView):
    required_permissions = {"post": PUBLIC}
    throttle_scope = "public_pay"

    @extend_schema(
        request=None,
        responses=s.GuestPaymentResultSerializer,
        operation_id="public_table_payment_confirm",
    )
    def post(self, request: Request, token: str, payment_id: UUID) -> Response:
        body = services.confirm_guest_payment(token=token, payment_id=payment_id)
        return Response(s.GuestPaymentResultSerializer(body).data)


class PublicTableReceiptView(PublicView):
    required_permissions = {"get": PUBLIC}

    @extend_schema(responses=s.GuestReceiptSerializer, operation_id="public_table_receipt")
    def get(self, request: Request, token: str, payment_id: UUID) -> Response:
        body = services.guest_receipt(token=token, payment_id=payment_id)
        return Response(s.GuestReceiptSerializer(body, context={"currency": body["currency"]}).data)


class PublicTableReceiptEmailView(PublicView):
    required_permissions = {"post": PUBLIC}
    throttle_scope = "public_pay"

    @extend_schema(
        request=s.ReceiptEmailInSerializer,
        responses=s.ReceiptEmailSerializer,
        operation_id="public_table_receipt_email",
    )
    def post(self, request: Request, token: str, payment_id: UUID) -> Response:
        data = s.ReceiptEmailInSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        queued = services.email_guest_receipt(
            token=token, payment_id=payment_id, email=data.validated_data["email"]
        )
        return Response(s.ReceiptEmailSerializer({"queued": queued}).data)


# --- Staff: settings, QR codes, guest orders ---


class PublicSettingsView(LocationAPIView):
    required_permissions = {"get": PUBLIC_MANAGE, "put": PUBLIC_MANAGE}

    def body(self, config: Any) -> dict[str, Any]:
        return s.PublicSettingsSerializer(config, context={"currency": self.location.currency}).data

    @extend_schema(responses=s.PublicSettingsSerializer, operation_id="public_settings_get")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(self.body(services.settings_for(self.location)))

    @extend_schema(
        request=s.PublicSettingsWriteSerializer,
        responses=s.PublicSettingsSerializer,
        operation_id="public_settings_update",
    )
    def put(self, request: Request, location_id: str) -> Response:
        serializer = s.PublicSettingsWriteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        config = services.update_settings(
            location=self.location, data=dict(serializer.validated_data), actor=self.actor
        )
        return Response(self.body(config))


class TableQrListView(LocationAPIView):
    required_permissions = {"get": PUBLIC_MANAGE}

    @extend_schema(responses=s.TableQrSerializer(many=True), operation_id="public_qr_list")
    def get(self, request: Request, location_id: str) -> Response:
        rows = [
            {
                "table_id": t.id,
                "table_name": t.name,
                "token": (token := services.table_qr_token(location=self.location, table=t)),
                "path": f"/t/{token}",
            }
            for t in floor.tables(self.location)
        ]
        return Response(s.TableQrSerializer(rows, many=True).data)


class TableQrRotateView(LocationAPIView):
    required_permissions = {"post": PUBLIC_MANAGE}

    @extend_schema(
        request=None, responses=s.PublicSettingsSerializer, operation_id="public_qr_rotate"
    )
    def post(self, request: Request, location_id: str) -> Response:
        config = services.rotate_qr_tokens(location=self.location, actor=self.actor)
        return Response(
            s.PublicSettingsSerializer(config, context={"currency": self.location.currency}).data
        )


class GuestOrderListView(LocationAPIView):
    required_permissions = {"get": ORDERS_VIEW}

    @extend_schema(
        parameters=[OpenApiParameter("status", str, required=False)],
        responses=s.StaffGuestOrderSerializer(many=True),
        operation_id="guest_orders_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        wanted = request.query_params.get("status") or None
        rows = selectors.guest_order_rows(self.location, status=wanted)
        return Response(s.StaffGuestOrderSerializer(rows, many=True).data)


class _GuestOrderAction(LocationAPIView):
    def respond(self, order: Any) -> Response:
        (row,) = selectors.guest_order_rows(self.location, order_id=order.id)
        return Response(s.StaffGuestOrderSerializer(row).data)


class GuestOrderConfirmView(_GuestOrderAction):
    required_permissions = {"post": ORDERS_CREATE}

    @extend_schema(
        request=None, responses=s.StaffGuestOrderSerializer, operation_id="guest_orders_confirm"
    )
    def post(self, request: Request, location_id: str, order_id: str) -> Response:
        order = services.confirm_guest_order(
            location=self.location, order_id=order_id, actor=self.actor
        )
        return self.respond(order)


class GuestOrderRejectView(_GuestOrderAction):
    required_permissions = {"post": ORDERS_CREATE}

    @extend_schema(
        request=None, responses=s.StaffGuestOrderSerializer, operation_id="guest_orders_reject"
    )
    def post(self, request: Request, location_id: str, order_id: str) -> Response:
        order = services.reject_guest_order(
            location=self.location, order_id=order_id, actor=self.actor
        )
        return self.respond(order)
