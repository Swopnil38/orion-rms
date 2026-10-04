from typing import Any

from django.conf import settings
from django.contrib.auth import login, logout
from django.middleware.csrf import get_token
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core import errors
from apps.core.access import AUTHENTICATED, PUBLIC
from apps.core.api.base import LocationAPIView

from .. import selectors, services
from ..models import User
from ..sessions import PIN_DEVICE_KEY, PIN_LOCATION_KEY
from .serializers import (
    ApprovalRequestSerializer,
    ApprovalSerializer,
    CsrfSerializer,
    DetailSerializer,
    LocationAccessSerializer,
    LoginSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetSerializer,
    PinLoginSerializer,
    SessionSerializer,
)


def _client_ip(request: Request) -> str:
    return str(request.META.get("REMOTE_ADDR", ""))


def _session_payload(request: Request) -> dict[str, Any]:
    user = request.user
    if not isinstance(user, User):
        raise errors.NotFound()
    access = selectors.accessible_locations(user)
    pin_location = request._request.session.get(PIN_LOCATION_KEY)
    if pin_location is not None:
        access = [a for a in access if str(a.location.id) == pin_location]
    return {
        "user": request.user,
        "session_kind": "pin" if pin_location else "password",
        "device": getattr(request._request, "device", None),
        "locations": [
            {
                "location": a.location,
                "roles": sorted(a.roles),
                "permissions": sorted(a.permissions),
            }
            for a in access
        ],
    }


class CsrfView(APIView):
    required_permissions = {"get": PUBLIC}
    authentication_classes: list[Any] = []

    @extend_schema(responses=CsrfSerializer, operation_id="auth_csrf")
    def get(self, request: Request) -> Response:
        return Response({"csrf_token": get_token(request._request)})


class LoginView(APIView):
    required_permissions = {"post": PUBLIC}
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(request=LoginSerializer, responses=SessionSerializer, operation_id="auth_login")
    def post(self, request: Request) -> Response:
        data = LoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = services.authenticate_password(
            email=data.validated_data["email"],
            password=data.validated_data["password"],
            ip=_client_ip(request),
        )
        login(request._request, user)
        request._request.session.set_expiry(settings.SESSION_COOKIE_AGE)
        request.user = user
        return Response(SessionSerializer(_session_payload(request)).data)


class PinLoginView(APIView):
    """Switch user on a registered POS/KDS/Host device with a PIN (PLT-02)."""

    required_permissions = {"post": PUBLIC}
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "pin"

    @extend_schema(
        request=PinLoginSerializer,
        responses=SessionSerializer,
        operation_id="auth_pin_login",
    )
    def post(self, request: Request) -> Response:
        device = getattr(request._request, "device", None)
        if device is None:
            raise errors.PermissionDenied(
                "PIN sign-in only works on a registered device.", code="device_not_registered"
            )
        data = PinLoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = services.authenticate_pin(device=device, pin=data.validated_data["pin"])
        login(request._request, user)
        session = request._request.session
        session[PIN_DEVICE_KEY] = str(device.pk)
        session[PIN_LOCATION_KEY] = str(device.location_id)
        session.set_expiry(settings.ORION_PIN_SESSION_SECONDS)
        request.user = user
        return Response(SessionSerializer(_session_payload(request)).data)


class LogoutView(APIView):
    required_permissions = {"post": AUTHENTICATED}

    @extend_schema(request=None, responses={204: None}, operation_id="auth_logout")
    def post(self, request: Request) -> Response:
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SessionView(APIView):
    required_permissions = {"get": AUTHENTICATED}

    @extend_schema(responses=SessionSerializer, operation_id="auth_session")
    def get(self, request: Request) -> Response:
        return Response(SessionSerializer(_session_payload(request)).data)


class PasswordResetRequestView(APIView):
    required_permissions = {"post": PUBLIC}
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(
        request=PasswordResetSerializer,
        responses={202: DetailSerializer},
        operation_id="auth_password_reset_request",
    )
    def post(self, request: Request) -> Response:
        data = PasswordResetSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.request_password_reset(email=data.validated_data["email"])
        return Response(
            {"detail": "If that email has an account, a reset link is on its way."},
            status=status.HTTP_202_ACCEPTED,
        )


class PasswordResetConfirmView(APIView):
    required_permissions = {"post": PUBLIC}
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(
        request=PasswordResetConfirmSerializer,
        responses=DetailSerializer,
        operation_id="auth_password_reset_confirm",
    )
    def post(self, request: Request) -> Response:
        data = PasswordResetConfirmSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.confirm_password_reset(**data.validated_data)
        return Response({"detail": "Your password has been changed. Sign in with it now."})


class LocationListView(APIView):
    """Locations the signed-in user can open, for the location picker."""

    required_permissions = {"get": AUTHENTICATED}

    @extend_schema(responses=LocationAccessSerializer(many=True), operation_id="locations_list")
    def get(self, request: Request) -> Response:
        return Response(
            LocationAccessSerializer(_session_payload(request)["locations"], many=True).data
        )


class ApprovalView(LocationAPIView):
    """J-03: a manager approves one action with their PIN; returns a single-use token (2 min)."""

    required_permissions = {"post": "location.view"}
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "pin"

    @extend_schema(
        request=ApprovalRequestSerializer,
        responses={201: ApprovalSerializer},
        operation_id="approvals_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(ApprovalRequestSerializer)
        issued = services.issue_approval(
            location=self.location, pin=data["pin"], action=data["action"], requested_by=self.actor
        )
        body = {
            "token": issued.token,
            "approver_name": issued.approver.full_name,
            "action": data["action"],
            "expires_at": issued.expires_at,
        }
        return Response(ApprovalSerializer(body).data, status=status.HTTP_201_CREATED)
