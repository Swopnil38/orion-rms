from __future__ import annotations

from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core import errors
from apps.core.api.base import LocationAPIView
from apps.core.pagination import CursorPagination

from .. import selectors, services
from . import serializers as s

VIEW = "alerts.view"


class AlertBase(LocationAPIView):
    def rec(self, rec_id: str) -> Any:
        return selectors.get_recommendation(self.location, rec_id, self.access.permissions)


class AlertFeedView(AlertBase):
    """PLT-07: the alerts feed, limited to what this person may see."""

    required_permissions = {"get": VIEW}
    pagination_class = CursorPagination

    @extend_schema(
        parameters=[s.FeedFilterSerializer],
        responses=s.RecommendationPageSerializer,
        operation_id="alerts_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        filters = s.FeedFilterSerializer(data=request.query_params)
        if not filters.is_valid():
            raise errors.ValidationError(fields=filters.errors)
        qs = selectors.feed(self.location, self.access.permissions, **filters.validated_data)
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(s.RecommendationSerializer(page, many=True).data)


class AlertSummaryView(AlertBase):
    required_permissions = {"get": VIEW}

    @extend_schema(responses=s.SummarySerializer, operation_id="alerts_summary")
    def get(self, request: Request, location_id: str) -> Response:
        qs = selectors.feed(self.location, self.access.permissions)
        return Response({"open": qs.count(), "critical": qs.filter(severity="critical").count()})


class AlertDetailView(AlertBase):
    required_permissions = {"get": VIEW}

    @extend_schema(responses=s.RecommendationSerializer, operation_id="alerts_retrieve")
    def get(self, request: Request, location_id: str, rec_id: str) -> Response:
        return Response(s.RecommendationSerializer(self.rec(rec_id)).data)


class AlertActionView(AlertBase):
    required_permissions = {"post": VIEW}
    idempotency_required = True

    @extend_schema(request=s.ApproveSerializer, responses=s.RecommendationSerializer)
    def post(self, request: Request, location_id: str, rec_id: str, action: str) -> Response:
        rec = self.rec(rec_id)
        if action == "approve":
            data = self.validated(s.ApproveSerializer)
            rec = services.approve(
                recommendation=rec, actor=self.actor, payload=data.get("payload")
            )
        elif action == "dismiss":
            data = self.validated(s.DismissSerializer)
            rec = services.dismiss(recommendation=rec, actor=self.actor, feedback=data["feedback"])
        else:
            data = self.validated(s.SnoozeSerializer)
            rec = services.snooze(recommendation=rec, actor=self.actor, until=data["until"])
        return Response(s.RecommendationSerializer(rec).data)
