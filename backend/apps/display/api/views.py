from __future__ import annotations

from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.api.base import LocationAPIView

from .. import selectors, services
from . import serializers as s

VIEW = "display.view"
PRESENT = "display.present"


class DisplayCurrentView(LocationAPIView):
    """The customer display feed (GET) and the cashier's "show this check" (PUT)."""

    required_permissions = {"get": VIEW, "put": PRESENT}

    def _body(self) -> dict[str, Any]:
        view = selectors.current_view(self.location)
        return dict(s.DisplaySerializer(view, context={"currency": self.location.currency}).data)

    @extend_schema(responses=s.DisplaySerializer, operation_id="display_current")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(self._body())

    @extend_schema(
        request=s.PresentSerializer, responses=s.DisplaySerializer, operation_id="display_present"
    )
    def put(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.PresentSerializer)
        services.present_check(location=self.location, check_id=data["check_id"])
        return Response(self._body())
