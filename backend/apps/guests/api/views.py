from __future__ import annotations

from typing import Any

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.api.base import LocationAPIView

from .. import selectors, services
from .serializers import (
    AnonymizeSerializer,
    GuestDetailSerializer,
    GuestExportSerializer,
    GuestSerializer,
    GuestVisitSerializer,
    GuestWriteSerializer,
)

VIEW = "guests.view"
EDIT = "guests.edit"
PRIVACY = "guests.privacy"


class GuestBase(LocationAPIView):
    def detail(self, guest: Any) -> dict[str, Any]:
        data = GuestSerializer(guest).data
        data["visits"] = GuestVisitSerializer(selectors.visits(guest), many=True).data
        return data


class GuestListView(GuestBase):
    required_permissions = {"get": VIEW, "post": EDIT}

    @extend_schema(
        parameters=[OpenApiParameter("q", str, required=False)],
        responses=GuestSerializer(many=True),
        operation_id="guests_search",
    )
    def get(self, request: Request, location_id: str) -> Response:
        rows = selectors.search(self.organization, request.query_params.get("q", ""))
        return Response(GuestSerializer(rows, many=True).data)

    @extend_schema(
        request=GuestWriteSerializer,
        responses={201: GuestDetailSerializer},
        operation_id="guests_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        guest = services.create_guest(
            organization=self.organization,
            data=self.validated(GuestWriteSerializer),
            actor=self.actor,
        )
        return Response(self.detail(guest), status=status.HTTP_201_CREATED)


class GuestDetailView(GuestBase):
    required_permissions = {"get": VIEW, "patch": EDIT}

    @extend_schema(responses=GuestDetailSerializer, operation_id="guests_retrieve")
    def get(self, request: Request, location_id: str, guest_id: str) -> Response:
        return Response(self.detail(selectors.get_guest(self.organization, guest_id)))

    @extend_schema(
        request=GuestWriteSerializer, responses=GuestDetailSerializer, operation_id="guests_update"
    )
    def patch(self, request: Request, location_id: str, guest_id: str) -> Response:
        guest = selectors.get_guest(self.organization, guest_id)
        guest = services.update_guest(
            guest=guest, data=self.validated(GuestWriteSerializer, partial=True)
        )
        return Response(self.detail(guest))


class GuestExportView(GuestBase):
    """GST-06: everything ORION holds about a guest, as JSON (audited)."""

    required_permissions = {"post": PRIVACY}

    @extend_schema(request=None, responses=GuestExportSerializer, operation_id="guests_export")
    def post(self, request: Request, location_id: str, guest_id: str) -> Response:
        guest = selectors.get_guest(self.organization, guest_id)
        return Response(services.export_data(guest=guest, actor=self.actor))


class GuestAnonymizeView(GuestBase):
    """GST-06: delete a guest's personal data; financial records are kept without the name."""

    required_permissions = {"post": PRIVACY}

    @extend_schema(
        request=AnonymizeSerializer, responses={204: None}, operation_id="guests_anonymize"
    )
    def post(self, request: Request, location_id: str, guest_id: str) -> Response:
        guest = selectors.get_guest(self.organization, guest_id)
        services.anonymize(
            guest=guest,
            actor=self.actor,
            reason=self.validated(AnonymizeSerializer).get("reason", ""),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
