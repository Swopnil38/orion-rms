from typing import Any

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core import errors
from apps.core.access import PUBLIC

from .. import selectors, services
from .serializers import (
    CurrentDeviceSerializer,
    DeviceCodeIssueSerializer,
    DeviceCodeSerializer,
    DeviceRegisterSerializer,
    DeviceSerializer,
    LocationSerializer,
    LocationUpdateSerializer,
)

LOCATION_VIEW = "location.view"
LOCATION_MANAGE = "location.manage"
DEVICES_MANAGE = "devices.manage"


class LocationDetailView(APIView):
    required_permissions = {"get": LOCATION_VIEW, "patch": LOCATION_MANAGE}

    @extend_schema(responses=LocationSerializer, operation_id="locations_retrieve")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(LocationSerializer(request.access.location).data)  # type: ignore[attr-defined]

    @extend_schema(
        request=LocationUpdateSerializer,
        responses=LocationSerializer,
        operation_id="locations_update",
    )
    def patch(self, request: Request, location_id: str) -> Response:
        data = LocationUpdateSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        location = services.update_location_profile(
            location=request.access.location,  # type: ignore[attr-defined]
            actor=request.user,
            changes=dict(data.validated_data),
        )
        return Response(LocationSerializer(location).data)


class DeviceListView(APIView):
    required_permissions = {"get": DEVICES_MANAGE}

    @extend_schema(responses=DeviceSerializer(many=True), operation_id="devices_list")
    def get(self, request: Request, location_id: str) -> Response:
        devices = selectors.devices_for_location(request.access.location)  # type: ignore[attr-defined]
        return Response(DeviceSerializer(devices, many=True).data)


class DeviceCodeView(APIView):
    required_permissions = {"post": DEVICES_MANAGE}

    @extend_schema(
        request=DeviceCodeIssueSerializer,
        responses={201: DeviceCodeSerializer},
        operation_id="devices_issue_code",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = DeviceCodeIssueSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        issued = services.issue_device_code(
            location=request.access.location,  # type: ignore[attr-defined]
            kind=data.validated_data["kind"],
            actor=request.user,
        )
        body = {
            "code": issued.code,
            "kind": issued.registration.kind,
            "expires_at": issued.registration.expires_at,
        }
        return Response(DeviceCodeSerializer(body).data, status=status.HTTP_201_CREATED)


class DeviceRevokeView(APIView):
    required_permissions = {"post": DEVICES_MANAGE}

    @extend_schema(request=None, responses=DeviceSerializer, operation_id="devices_revoke")
    def post(self, request: Request, location_id: str, device_id: str) -> Response:
        device = selectors.get_device_at_location(request.access.location, device_id)  # type: ignore[attr-defined]
        if device is None:
            raise errors.NotFound()
        device = services.revoke_device(device=device, actor=request.user)
        return Response(DeviceSerializer(device).data)


class DeviceRegisterView(APIView):
    """A tablet exchanges a one-time code for a long-lived device cookie (PLT-04)."""

    required_permissions = {"post": PUBLIC}
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "device_register"

    @extend_schema(
        request=DeviceRegisterSerializer,
        responses={201: CurrentDeviceSerializer},
        operation_id="devices_register",
    )
    def post(self, request: Request) -> Response:
        data = DeviceRegisterSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        registered = services.register_device(
            code=data.validated_data["code"], name=data.validated_data["name"]
        )
        response = Response(
            CurrentDeviceSerializer(registered.device).data, status=status.HTTP_201_CREATED
        )
        response.set_cookie(
            settings.ORION_DEVICE_COOKIE,
            registered.token,
            max_age=settings.ORION_DEVICE_COOKIE_AGE,
            httponly=True,
            secure=not settings.DEBUG and request.is_secure(),
            samesite="Lax",
        )
        return response


class CurrentDeviceView(APIView):
    """Which registered device is this browser? 404 when it is not a registered device."""

    required_permissions = {"get": PUBLIC}

    @extend_schema(responses=CurrentDeviceSerializer, operation_id="devices_current")
    def get(self, request: Request) -> Response:
        device: Any = getattr(request._request, "device", None)
        if device is None:
            raise errors.NotFound("This browser is not registered as a device.")
        return Response(CurrentDeviceSerializer(device).data)
