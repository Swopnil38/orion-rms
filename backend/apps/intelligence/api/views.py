from __future__ import annotations

from datetime import date
from typing import Any

from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.permissions import FORECAST_VIEW, REPORTS_VIEW
from apps.core import errors
from apps.core.api.base import LocationAPIView
from apps.core.money import round_half_up
from apps.core.pagination import CursorPagination
from apps.core.time import business_day

from .. import selectors, services
from ..atlas.forecast import MODEL_VERSION as FORECAST_MODEL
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
        parameters=[
            s.FeedFilterSerializer,
            OpenApiParameter("cursor", OpenApiTypes.STR, required=False, description="Page cursor"),
        ],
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


class AlertApproveView(AlertActionView):
    @extend_schema(request=s.ApproveSerializer, responses=s.RecommendationSerializer)
    def post(self, request: Request, location_id: str, rec_id: str, action: str) -> Response:
        return super().post(request, location_id, rec_id, action)


class AlertDismissView(AlertActionView):
    @extend_schema(request=s.DismissSerializer, responses=s.RecommendationSerializer)
    def post(self, request: Request, location_id: str, rec_id: str, action: str) -> Response:
        return super().post(request, location_id, rec_id, action)


class AlertSnoozeView(AlertActionView):
    @extend_schema(request=s.SnoozeSerializer, responses=s.RecommendationSerializer)
    def post(self, request: Request, location_id: str, rec_id: str, action: str) -> Response:
        return super().post(request, location_id, rec_id, action)


def _estimate(row: Any, **extra: Any) -> dict[str, Any]:
    return {"value": row.value, "lower": row.lower, "upper": row.upper, **extra}


class ForecastView(LocationAPIView):
    """AI-ATLAS: the stored demand forecast for a day (covers by hour, busiest items).

    ``forecast.view`` rather than ``reports.view`` so the chef can plan prep from it; the sales
    estimate is money and is only included for people who also hold ``reports.view``."""

    required_permissions = {"get": FORECAST_VIEW}

    @extend_schema(
        parameters=[
            OpenApiParameter("day", OpenApiTypes.DATE, required=False, description="Business day")
        ],
        responses=s.ForecastSerializer,
        operation_id="forecast_retrieve",
    )
    def get(self, request: Request, location_id: str) -> Response:
        raw = request.query_params.get("day")
        try:
            day = date.fromisoformat(raw) if raw else business_day(self.location, timezone.now())
        except ValueError:
            raise errors.ValidationError(fields={"day": ["Use YYYY-MM-DD."]}) from None
        f = selectors.forecast_day(self.location, day, model_version=FORECAST_MODEL)
        sales = None
        if f.sales is not None and self.has_perm(REPORTS_VIEW):
            sales = {k: round_half_up(getattr(f.sales, k)) for k in ("value", "lower", "upper")}
        data = {
            "day": day,
            "model_version": f.model_version,
            "generated_at": f.generated_at,
            "covers": _estimate(f.covers) if f.covers else None,
            "sales": sales,
            "covers_by_hour": [_estimate(r, hour=r.hour) for r in f.covers_by_hour],
            "top_items": [_estimate(r, item_id=r.subject_id, name=name) for r, name in f.top_items],
            "inputs": f.covers.inputs if f.covers else {},
        }
        return Response(
            s.ForecastSerializer(data, context={"currency": self.location.currency}).data
        )
