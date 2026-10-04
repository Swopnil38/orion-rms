from __future__ import annotations

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core import errors
from apps.core.api.base import LocationAPIView
from apps.core.pagination import CursorPagination

from .. import selectors
from .serializers import AuditEntrySerializer, AuditFilterSerializer, AuditPageSerializer


class AuditLogView(LocationAPIView):
    """Read-only audit log (PLT-05). There is deliberately no write endpoint."""

    required_permissions = {"get": "audit.view"}
    pagination_class = CursorPagination

    @extend_schema(
        parameters=[
            AuditFilterSerializer,
            OpenApiParameter("cursor", str, required=False, description="From next/previous"),
            OpenApiParameter("page_size", int, required=False, description="Up to 200"),
        ],
        responses=AuditPageSerializer,
        operation_id="audit_log",
    )
    def get(self, request: Request, location_id: str) -> Response:
        filters = AuditFilterSerializer(data=request.query_params)
        if not filters.is_valid():
            raise errors.ValidationError(fields=filters.errors)
        qs = selectors.entries(self.location, **filters.validated_data)
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(AuditEntrySerializer(page, many=True).data)
