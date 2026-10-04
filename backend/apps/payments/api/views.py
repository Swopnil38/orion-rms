from __future__ import annotations

from datetime import date
from typing import Any

from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core import errors
from apps.core.access import WEBHOOK
from apps.core.api.base import LocationAPIView
from apps.core.time import business_day
from apps.integrations import registry
from apps.integrations import services as integrations
from apps.orders import selectors as orders

from .. import selectors, services
from ..receipts import receipt_data, receipt_text
from . import serializers as s

ORDERS_VIEW = "orders.view"
TAKE = "payments.take"
DRAWER = "payments.cash_drawer"
VARIANCE = "payments.cash_variance"
HOUSE_ACCOUNTS = "payments.house_accounts"


class PaymentsBase(LocationAPIView):
    def ctx(self, **extra: Any) -> dict[str, Any]:
        return {"currency": self.location.currency, **extra}

    def check_payments(self, check_id: Any) -> dict[str, Any]:
        check = orders.get_check(self.location, check_id)
        body = {
            "payments": selectors.payments_for_check(self.location, check.id),
            "total": check.total,
            "paid_total": check.paid_total,
            "balance_due": check.balance_due,
            "pending": selectors.pending_amount(self.location, check.id),
            "tip_options": selectors.tip_options(self.location, check),
        }
        return s.CheckPaymentsSerializer(body, context=self.ctx()).data


class CheckPaymentsView(PaymentsBase):
    required_permissions = {"get": ORDERS_VIEW, "post": TAKE}
    idempotency_required = True

    @extend_schema(responses=s.CheckPaymentsSerializer, operation_id="check_payments_list")
    def get(self, request: Request, location_id: str, check_id: str) -> Response:
        return Response(self.check_payments(check_id))

    @extend_schema(
        request=s.PaymentCreateSerializer,
        responses={201: s.PaymentSerializer},
        operation_id="check_payments_create",
    )
    def post(self, request: Request, location_id: str, check_id: str) -> Response:
        check = orders.get_check(self.location, check_id)
        data = self.validated(s.PaymentCreateSerializer)
        common = {
            "location": self.location,
            "check_id": check.id,
            "amount": data["amount"],
            "tip": data.get("tip", 0),
            "seat": data.get("seat"),
            "actor": self.actor,
            "client_id": data.get("id"),
        }
        if data["tender"] == "card":
            payment = services.start_card_payment(reader_id=data["reader_id"], **common)
        elif data["tender"] == "house":
            payment = services.charge_house_account(
                account_id=data["house_account_id"],
                approval_token=data.get("approval_token") or None,
                **common,
            )
        else:
            payment = services.pay_cash(
                tendered=data["tendered"], drawer_id=data.get("drawer_id"), **common
            )
        return Response(
            s.PaymentSerializer(payment, context=self.ctx()).data, status=status.HTTP_201_CREATED
        )


class CheckSplitView(PaymentsBase):
    required_permissions = {"get": ORDERS_VIEW}

    @extend_schema(
        parameters=[
            OpenApiParameter("by", str, enum=["even", "seat", "items"]),
            OpenApiParameter("ways", int, required=False),
            OpenApiParameter("item_ids", str, required=False, description="Comma-separated"),
        ],
        responses=s.SplitPartSerializer(many=True),
        operation_id="check_split",
    )
    def get(self, request: Request, location_id: str, check_id: str) -> Response:
        by = request.query_params.get("by", "even")
        if by not in ("even", "seat", "items"):
            raise errors.ValidationError(fields={"by": ["Use even, seat or items."]})
        try:
            ways = int(request.query_params.get("ways", "2"))
            ids = [i for i in request.query_params.get("item_ids", "").split(",") if i]
            from uuid import UUID

            item_ids = [UUID(i) for i in ids]
        except ValueError:
            raise errors.ValidationError("Check the split options.") from None
        if not 1 <= ways <= 50:
            raise errors.ValidationError(fields={"ways": ["Between 1 and 50."]})
        parts = selectors.split(self.location, check_id, by=by, ways=ways, item_ids=item_ids)
        return Response(s.SplitPartSerializer(parts, many=True, context=self.ctx()).data)


class PaymentCancelView(PaymentsBase):
    required_permissions = {"post": TAKE}
    idempotency_required = True

    @extend_schema(request=None, responses=s.PaymentSerializer, operation_id="payments_cancel")
    def post(self, request: Request, location_id: str, payment_id: str) -> Response:
        payment = selectors.get_payment(self.location, payment_id)
        payment = services.cancel_payment(payment=payment, actor=self.actor)
        return Response(s.PaymentSerializer(payment, context=self.ctx()).data)


class PaymentRefundView(PaymentsBase):
    required_permissions = {"post": TAKE}
    idempotency_required = True

    @extend_schema(
        request=s.RefundCreateSerializer,
        responses={201: s.RefundSerializer},
        operation_id="payments_refund",
    )
    def post(self, request: Request, location_id: str, payment_id: str) -> Response:
        payment = selectors.get_payment(self.location, payment_id)
        data = self.validated(s.RefundCreateSerializer)
        done = services.refund(
            payment=payment,
            amount=data["amount"],
            tip_amount=data.get("tip_amount", 0),
            reason=data["reason"],
            actor=self.actor,
            approval_token=data.get("approval_token") or None,
            drawer_id=data.get("drawer_id"),
        )
        return Response(
            s.RefundSerializer(done, context=self.ctx()).data, status=status.HTTP_201_CREATED
        )


class TerminalTokenView(PaymentsBase):
    required_permissions = {"post": TAKE}

    @extend_schema(
        request=None, responses=s.ConnectionTokenSerializer, operation_id="terminal_token"
    )
    def post(self, request: Request, location_id: str) -> Response:
        return Response({"secret": services.terminal_connection_token(location=self.location)})


class ReceiptView(PaymentsBase):
    required_permissions = {"get": ORDERS_VIEW}

    @extend_schema(responses=s.CheckReceiptSerializer, operation_id="check_receipt")
    def get(self, request: Request, location_id: str, check_id: str) -> Response:
        data = receipt_data(self.location, check_id)
        data["text"] = receipt_text(data)
        return Response(s.CheckReceiptSerializer(data, context=self.ctx()).data)


class ReceiptEmailView(PaymentsBase):
    required_permissions = {"post": TAKE}
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "public"

    @extend_schema(
        request=s.EmailReceiptSerializer,
        responses=s.EmailReceiptResultSerializer,
        operation_id="check_receipt_email",
    )
    def post(self, request: Request, location_id: str, check_id: str) -> Response:
        check = orders.get_check(self.location, check_id)
        email = self.validated(s.EmailReceiptSerializer).get("email") or ""
        if not email and check.guest_id:
            email = orders_guest_email(self.location, check.guest_id)
        if not email:
            raise errors.ValidationError(fields={"email": ["Enter an email address."]})
        queued = services.email_receipt(
            location=self.location, check_id=check.id, email=email, actor=self.actor
        )
        return Response({"queued": queued})


def orders_guest_email(location: Any, guest_id: Any) -> str:
    from apps.guests import selectors as guests

    return str(guests.get_guest(location.organization, guest_id).email or "")


# --- Cash drawers (POS-08) ---------------------------------------------------------------------


class DrawerBase(PaymentsBase):
    def session_body(self, sessions: Any, many: bool = False) -> Any:
        rows = list(sessions) if many else [sessions]
        expected = (
            {str(r.id): selectors.expected_cash(r) for r in rows if r.status == "open"}
            if self.has_perm(VARIANCE)
            else {}
        )
        ctx = self.ctx(show_variance=self.has_perm(VARIANCE), expected=expected)
        return s.DrawerSessionSerializer(rows if many else rows[0], many=many, context=ctx).data


class DrawerListView(DrawerBase):
    required_permissions = {"get": DRAWER, "post": VARIANCE}

    @extend_schema(responses=s.DrawerSerializer(many=True), operation_id="drawers_list")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(s.DrawerSerializer(selectors.drawers(self.location), many=True).data)

    @extend_schema(
        request=s.DrawerSerializer,
        responses={201: s.DrawerSerializer},
        operation_id="drawers_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        drawer = services.save_drawer(
            location=self.location, name=self.validated(s.DrawerSerializer)["name"]
        )
        return Response(s.DrawerSerializer(drawer).data, status=status.HTTP_201_CREATED)


class DrawerOpenView(DrawerBase):
    required_permissions = {"post": DRAWER}
    idempotency_required = True

    @extend_schema(
        request=s.DrawerOpenSerializer,
        responses={201: s.DrawerSessionSerializer},
        operation_id="drawers_open",
    )
    def post(self, request: Request, location_id: str, drawer_id: str) -> Response:
        session = services.open_drawer(
            location=self.location,
            drawer_id=drawer_id,
            opening_float=self.validated(s.DrawerOpenSerializer)["opening_float"],
            actor=self.actor,
        )
        return Response(self.session_body(session), status=status.HTTP_201_CREATED)


class DrawerSessionListView(DrawerBase):
    required_permissions = {"get": DRAWER}

    @extend_schema(
        parameters=[OpenApiParameter("day", str, required=False)],
        responses=s.DrawerSessionSerializer(many=True),
        operation_id="drawer_sessions_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        raw = request.query_params.get("day")
        try:
            day = date.fromisoformat(raw) if raw else business_day(self.location, timezone.now())
        except ValueError:
            raise errors.ValidationError(fields={"day": ["Use YYYY-MM-DD."]}) from None
        sessions = selectors.sessions_for_day(self.location, day) | selectors.open_sessions(
            self.location
        )
        return Response(self.session_body(sessions.distinct(), many=True))


class DrawerMovementView(DrawerBase):
    required_permissions = {"get": DRAWER, "post": DRAWER}
    idempotency_required = True

    @extend_schema(
        responses=s.DrawerMovementSerializer(many=True), operation_id="drawer_movements_list"
    )
    def get(self, request: Request, location_id: str, session_id: str) -> Response:
        session = selectors.get_session(self.location, session_id)
        if not self.has_perm(VARIANCE):
            raise errors.PermissionDenied()
        return Response(
            s.DrawerMovementSerializer(
                selectors.movements(session), many=True, context=self.ctx()
            ).data
        )

    @extend_schema(
        request=s.DrawerMovementCreateSerializer,
        responses={201: s.DrawerMovementSerializer},
        operation_id="drawer_movements_create",
    )
    def post(self, request: Request, location_id: str, session_id: str) -> Response:
        session = selectors.get_session(self.location, session_id)
        data = self.validated(s.DrawerMovementCreateSerializer)
        movement = services.pay_in_out(session=session, actor=self.actor, **data)
        return Response(
            s.DrawerMovementSerializer(movement, context=self.ctx()).data,
            status=status.HTTP_201_CREATED,
        )


class DrawerCloseView(DrawerBase):
    required_permissions = {"post": DRAWER}
    idempotency_required = True

    @extend_schema(
        request=s.DrawerCloseSerializer,
        responses=s.DrawerSessionSerializer,
        operation_id="drawer_sessions_close",
    )
    def post(self, request: Request, location_id: str, session_id: str) -> Response:
        session = selectors.get_session(self.location, session_id)
        session = services.close_drawer(
            session=session,
            counted_cash=self.validated(s.DrawerCloseSerializer)["counted_cash"],
            actor=self.actor,
        )
        return Response(self.session_body(selectors.get_session(self.location, session.id)))


# --- House accounts (POS-04 [R2]) --------------------------------------------------------------


class HouseAccountBase(PaymentsBase):
    def account_body(self, account: Any, *, many: bool = False) -> Any:
        ctx = self.ctx(full=self.has_perm(HOUSE_ACCOUNTS))
        return s.HouseAccountSerializer(account, many=many, context=ctx).data


class HouseAccountListView(HouseAccountBase):
    """POS lists active accounts to charge (names only); managers see balances and all accounts."""

    required_permissions = {"get": TAKE, "post": HOUSE_ACCOUNTS}

    @extend_schema(
        responses=s.HouseAccountSerializer(many=True), operation_id="house_accounts_list"
    )
    def get(self, request: Request, location_id: str) -> Response:
        accounts = selectors.house_accounts(
            self.organization, active_only=not self.has_perm(HOUSE_ACCOUNTS)
        )
        return Response(self.account_body(accounts, many=True))

    @extend_schema(
        request=s.HouseAccountWriteSerializer,
        responses={201: s.HouseAccountSerializer},
        operation_id="house_accounts_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        account = services.save_house_account(
            organization=self.organization,
            data=self.validated(s.HouseAccountWriteSerializer),
            actor=self.actor,
        )
        return Response(self.account_body(account), status=status.HTTP_201_CREATED)


class HouseAccountDetailView(HouseAccountBase):
    required_permissions = {"patch": HOUSE_ACCOUNTS}

    @extend_schema(
        request=s.HouseAccountWriteSerializer,
        responses=s.HouseAccountSerializer,
        operation_id="house_accounts_update",
    )
    def patch(self, request: Request, location_id: str, account_id: str) -> Response:
        account = selectors.get_house_account(self.organization, account_id)
        account = services.save_house_account(
            organization=self.organization,
            account=account,
            data=self.validated(s.HouseAccountWriteSerializer, partial=True),
            actor=self.actor,
        )
        return Response(self.account_body(account))


class HouseAccountStatementView(HouseAccountBase):
    required_permissions = {"get": HOUSE_ACCOUNTS}

    @extend_schema(
        parameters=[
            OpenApiParameter("start", OpenApiTypes.DATE, required=False),
            OpenApiParameter("end", OpenApiTypes.DATE, required=False),
        ],
        responses=s.HouseStatementSerializer,
        operation_id="house_accounts_statement",
    )
    def get(self, request: Request, location_id: str, account_id: str) -> Response:
        account = selectors.get_house_account(self.organization, account_id)
        today = business_day(self.location, timezone.now())
        raw_start = request.query_params.get("start")
        raw_end = request.query_params.get("end")
        try:
            start = date.fromisoformat(raw_start) if raw_start else today.replace(day=1)
            end = date.fromisoformat(raw_end) if raw_end else today
        except ValueError:
            raise errors.ValidationError("Use YYYY-MM-DD dates.") from None
        if end < start:
            raise errors.ValidationError(fields={"end": ["The end is before the start."]})
        statement = selectors.house_statement(account, start, end)
        ctx = self.ctx(full=True)
        return Response(s.HouseStatementSerializer(statement, context=ctx).data)


class HouseSettlementView(HouseAccountBase):
    """Record money received against an account's balance."""

    required_permissions = {"post": HOUSE_ACCOUNTS}
    idempotency_required = True

    @extend_schema(
        request=s.HouseSettlementCreateSerializer,
        responses={201: s.HouseEntrySerializer},
        operation_id="house_accounts_settle",
    )
    def post(self, request: Request, location_id: str, account_id: str) -> Response:
        data = self.validated(s.HouseSettlementCreateSerializer)
        entry = services.record_house_payment(
            location=self.location,
            account_id=account_id,
            amount=data["amount"],
            method=data["method"],
            reference=data.get("reference", ""),
            actor=self.actor,
            client_id=data.get("id"),
        )
        return Response(
            s.HouseEntrySerializer(entry, context=self.ctx()).data, status=status.HTTP_201_CREATED
        )


# --- Stripe webhook ----------------------------------------------------------------------------


class StripeWebhookView(APIView):
    """Stripe events (Architecture §7.3): verify, store once per event ID, process in Celery."""

    required_permissions = {"post": WEBHOOK}
    authentication_classes: list[type] = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "webhook"

    @extend_schema(exclude=True)
    def post(self, request: Request) -> Response:
        try:
            event = registry.payments().parse_webhook(
                payload=request.body, signature=request.headers.get("Stripe-Signature", "")
            )
        except ValueError:
            raise errors.PermissionDenied("Invalid signature.") from None
        row_id, created = integrations.store_webhook_event(
            provider="stripe",
            event_id=str(event.get("id", "")),
            event_type=str(event.get("type", "")),
            payload=event,
        )
        if created:
            from ..tasks import process_stripe_event

            process_stripe_event.delay(str(row_id))
        return Response({"received": True})
