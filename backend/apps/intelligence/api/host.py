"""AI-HOST endpoints for the host stand: table suggestion, turn times, waitlist ETA, no-show risk.

They sit next to the floor routes (``floor/…``, ``waitlist/…``, ``reservations/…``) but live here
because intelligence reads floor selectors, never the other way round.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts import permissions as perms
from apps.core import errors
from apps.core.api.base import LocationAPIView
from apps.core.time import business_day
from apps.floor import selectors as floor

from ..host import rules as host

# --- Serializers -------------------------------------------------------------------------------


class TurnSerializer(serializers.Serializer):
    minutes = serializers.IntegerField()
    samples = serializers.IntegerField()
    basis = serializers.ChoiceField(choices=["party_daypart", "party", "default"])


class TableSuggestionSerializer(serializers.Serializer):
    table_id = serializers.UUIDField()
    name = serializers.CharField()
    section_id = serializers.UUIDField(allow_null=True)
    section_name = serializers.CharField()
    seats_min = serializers.IntegerField()
    seats_max = serializers.IntegerField()
    score = serializers.IntegerField()
    free_until = serializers.DateTimeField(allow_null=True)
    reasons = serializers.ListField(child=serializers.CharField())


class SuggestionsSerializer(serializers.Serializer):
    party_size = serializers.IntegerField()
    predicted_turn = TurnSerializer(source="turn")
    tables = TableSuggestionSerializer(many=True)
    message = serializers.CharField()


class PartySizeSerializer(serializers.Serializer):
    party_size = serializers.IntegerField(min_value=1, max_value=200)


class TurnRowSerializer(serializers.Serializer):
    party = serializers.CharField()
    daypart = serializers.CharField()
    minutes = serializers.IntegerField()
    samples = serializers.IntegerField()
    basis = serializers.CharField()


class WaitEtaSerializer(serializers.Serializer):
    entry_id = serializers.UUIDField()
    party_size = serializers.IntegerField()
    position = serializers.IntegerField()
    status = serializers.CharField()
    quoted_minutes = serializers.IntegerField()
    waited_minutes = serializers.IntegerField()
    eta_minutes = serializers.IntegerField(allow_null=True)
    eta_at = serializers.DateTimeField(allow_null=True)
    table_id = serializers.UUIDField(allow_null=True)
    table_name = serializers.CharField()
    explanation = serializers.CharField()


class RiskFactorSerializer(serializers.Serializer):
    factor = serializers.CharField()
    points = serializers.IntegerField()
    detail = serializers.CharField()


class NoShowRiskSerializer(serializers.Serializer):
    reservation_id = serializers.UUIDField()
    party_size = serializers.IntegerField()
    starts_at = serializers.DateTimeField()
    status = serializers.CharField()
    score = serializers.IntegerField()
    level = serializers.ChoiceField(choices=["low", "medium", "high"])
    reasons = RiskFactorSerializer(many=True)


def _day(raw: str | None, location: Any) -> date:
    if not raw:
        return business_day(location, timezone.now())
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise errors.ValidationError(fields={"day": ["Use YYYY-MM-DD."]}) from None


# --- Views -------------------------------------------------------------------------------------


class SuggestTableView(LocationAPIView):
    """Ranked tables for a party seated now, with reasons (fit, section balance, bookings)."""

    required_permissions = {"get": perms.FLOOR_SEAT}

    @extend_schema(
        parameters=[OpenApiParameter("party_size", int, required=True)],
        responses=SuggestionsSerializer,
        operation_id="floor_suggest_table",
    )
    def get(self, request: Request, location_id: str) -> Response:
        params = PartySizeSerializer(data=request.query_params)
        if not params.is_valid():
            raise errors.ValidationError(fields=params.errors)
        result = host.suggest_tables(
            self.location, params.validated_data["party_size"], timezone.now()
        )
        return Response(SuggestionsSerializer(result).data)


class TurnTimesView(LocationAPIView):
    """Predicted table turn by party size and daypart, and what each prediction is based on."""

    required_permissions = {"get": perms.FLOOR_VIEW}

    @extend_schema(responses=TurnRowSerializer(many=True), operation_id="floor_turn_times")
    def get(self, request: Request, location_id: str) -> Response:
        rows = host.turn_table(self.location, timezone.now())
        return Response(TurnRowSerializer(rows, many=True).data)


class WaitlistEtaView(LocationAPIView):
    """Live ETA for each waiting party from predicted turns and upcoming bookings."""

    required_permissions = {"get": perms.FLOOR_VIEW}

    @extend_schema(responses=WaitEtaSerializer(many=True), operation_id="waitlist_eta")
    def get(self, request: Request, location_id: str) -> Response:
        rows = host.waitlist_eta(self.location, timezone.now())
        return Response(WaitEtaSerializer(rows, many=True).data)


class NoShowRiskView(LocationAPIView):
    """No-show risk (0–100 with reasons) for a business day's open bookings."""

    required_permissions = {"get": perms.FLOOR_MANAGE_RESERVATIONS}

    @extend_schema(
        parameters=[OpenApiParameter("day", str, required=False)],
        responses=NoShowRiskSerializer(many=True),
        operation_id="reservations_no_show_risk",
    )
    def get(self, request: Request, location_id: str) -> Response:
        day = _day(request.query_params.get("day"), self.location)
        rows = host.no_show_risk(
            self.location, floor.active_reservations_for_day(self.location, day)
        )
        return Response(NoShowRiskSerializer(rows, many=True).data)
