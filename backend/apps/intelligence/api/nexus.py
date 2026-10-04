"""AI-NEXUS / KDS-07 endpoints: cook times, station load and course pacing for KDS and expo."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts import permissions as perms
from apps.core import errors
from apps.core.api.base import LocationAPIView

from ..nexus import rules as nexus

# --- Serializers -------------------------------------------------------------------------------


class CookTimeSerializer(serializers.Serializer):
    item_id = serializers.UUIDField()
    name = serializers.CharField()
    median_seconds = serializers.IntegerField()
    samples = serializers.IntegerField()
    used_for_estimates = serializers.BooleanField()


class CookTimesSerializer(serializers.Serializer):
    history_days = serializers.IntegerField()
    min_samples = serializers.IntegerField()
    default_seconds = serializers.DictField(child=serializers.IntegerField())
    items = CookTimeSerializer(many=True)


class LateTicketSerializer(serializers.Serializer):
    ticket_id = serializers.UUIDField()
    check_id = serializers.UUIDField()
    check_number = serializers.IntegerField()
    table_label = serializers.CharField()
    fired_at = serializers.DateTimeField()
    estimated_done_at = serializers.DateTimeField()
    target_at = serializers.DateTimeField()
    minutes_over = serializers.IntegerField()


class StationLoadSerializer(serializers.Serializer):
    station_id = serializers.UUIDField()
    name = serializers.CharField()
    target_minutes = serializers.IntegerField()
    open_tickets = serializers.IntegerField()
    pending_items = serializers.IntegerField()
    estimated_minutes = serializers.IntegerField()
    late_tickets = LateTicketSerializer(many=True, source="late")


class KitchenLoadSerializer(serializers.Serializer):
    server_time = serializers.DateTimeField()
    model_version = serializers.CharField()
    stations = StationLoadSerializer(many=True)


class PacingSuggestionSerializer(serializers.Serializer):
    check_id = serializers.UUIDField()
    check_number = serializers.IntegerField()
    table_label = serializers.CharField()
    course = serializers.CharField()
    after_course = serializers.CharField()
    current_ready_at = serializers.DateTimeField()
    eat_seconds = serializers.IntegerField()
    next_cook_seconds = serializers.IntegerField()
    fire_at = serializers.DateTimeField()
    due = serializers.BooleanField()
    items = serializers.IntegerField()
    explanation = serializers.CharField()


class PacingSerializer(serializers.Serializer):
    server_time = serializers.DateTimeField()
    model_version = serializers.CharField()
    suggestions = PacingSuggestionSerializer(many=True)


class PacingFilterSerializer(serializers.Serializer):
    check_id = serializers.UUIDField(required=False)


# --- Views -------------------------------------------------------------------------------------


class CookTimesView(LocationAPIView):
    """Rolling median cook time per menu item (AI-NEXUS cook-time tracking)."""

    required_permissions = {"get": perms.KITCHEN_VIEW}

    @extend_schema(responses=CookTimesSerializer, operation_id="kitchen_cook_times")
    def get(self, request: Request, location_id: str) -> Response:
        rows = [
            {**asdict(r), "used_for_estimates": r.samples >= nexus.MIN_SAMPLES}
            for r in nexus.cook_times(self.location, timezone.now())
        ]
        body = {
            "history_days": nexus.HISTORY_DAYS,
            "min_samples": nexus.MIN_SAMPLES,
            "default_seconds": nexus.DEFAULT_COOK_SECONDS,
            "items": rows,
        }
        return Response(CookTimesSerializer(body).data)


class KitchenLoadView(LocationAPIView):
    """Station load and tickets projected to miss their target (KDS-07, for KDS and expo)."""

    required_permissions = {"get": perms.KITCHEN_VIEW}

    @extend_schema(responses=KitchenLoadSerializer, operation_id="kitchen_load")
    def get(self, request: Request, location_id: str) -> Response:
        now = timezone.now()
        body: dict[str, Any] = {
            "server_time": now,
            "model_version": nexus.MODEL_VERSION,
            "stations": nexus.station_load(self.location, now),
        }
        return Response(KitchenLoadSerializer(body).data)


class PacingView(LocationAPIView):
    """When to fire each open check's next course (KDS-07 course pacing), soonest first."""

    required_permissions = {"get": perms.KITCHEN_VIEW}

    @extend_schema(
        parameters=[OpenApiParameter("check_id", str, required=False)],
        responses=PacingSerializer,
        operation_id="kitchen_pacing",
    )
    def get(self, request: Request, location_id: str) -> Response:
        filters = PacingFilterSerializer(data=request.query_params)
        if not filters.is_valid():
            raise errors.ValidationError(fields=filters.errors)
        now = timezone.now()
        body = {
            "server_time": now,
            "model_version": nexus.MODEL_VERSION,
            "suggestions": nexus.pacing(
                self.location, now, check_id=filters.validated_data.get("check_id")
            ),
        }
        return Response(PacingSerializer(body).data)
