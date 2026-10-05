"""AI-SAGE endpoints: the menu engineering matrix (MNU-06) and upsell suggestions (POS-10).

They sit next to the menu routes (``menu/…``) but live here because intelligence reads menu,
order and inventory selectors, never the other way round.
"""

from __future__ import annotations

from uuid import UUID

from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts import permissions as perms
from apps.core import errors
from apps.core.api.base import LocationAPIView, MoneyField
from apps.core.time import business_day

from ..sage import engineering, rewrite, upsell
from . import serializers as s

# --- Serializers -------------------------------------------------------------------------------


class MatrixRowSerializer(serializers.Serializer):
    item_id = serializers.UUIDField()
    name = serializers.CharField()
    category = serializers.CharField()
    units = serializers.IntegerField()
    price = MoneyField()
    plate_cost = MoneyField()
    margin = MoneyField()
    margin_total = MoneyField()
    food_cost_bp = serializers.IntegerField()
    mix_bp = serializers.IntegerField()
    quadrant = serializers.ChoiceField(choices=["star", "plowhorse", "puzzle", "dog", ""])
    hint = serializers.CharField()


class UnclassifiedSerializer(serializers.Serializer):
    item_id = serializers.UUIDField()
    name = serializers.CharField()
    reason = serializers.CharField()


class MatrixSerializer(serializers.Serializer):
    period_start = serializers.DateField()
    period_end = serializers.DateField()
    total_units = serializers.IntegerField()
    popularity_threshold_bp = serializers.IntegerField()
    margin_threshold = MoneyField()
    rows = MatrixRowSerializer(many=True)
    unclassified = UnclassifiedSerializer(many=True)
    message = serializers.CharField()


class UpsellQuerySerializer(serializers.Serializer):
    item_ids = serializers.ListField(
        child=serializers.UUIDField(), min_length=1, max_length=upsell.MAX_CART_ITEMS
    )


class SuggestionSerializer(serializers.Serializer):
    item_id = serializers.UUIDField()
    name = serializers.CharField()
    price = MoneyField()
    because_item_id = serializers.UUIDField()
    because_name = serializers.CharField()
    checks_together = serializers.IntegerField()
    confidence_bp = serializers.IntegerField()
    reason = serializers.CharField()


class UpsellResponseSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    suggestions = SuggestionSerializer(many=True)


class UpsellSettingsSerializer(serializers.Serializer):
    upsell_enabled = serializers.BooleanField()


class AcceptSerializer(serializers.Serializer):
    check_id = serializers.UUIDField()
    item_id = serializers.UUIDField()
    suggested_item_id = serializers.UUIDField()


class AcceptedSerializer(serializers.Serializer):
    recorded = serializers.BooleanField()


# --- Views -------------------------------------------------------------------------------------


class MenuEngineeringView(LocationAPIView):
    """Stars, plowhorses, puzzles and dogs from the last 28 days of sales and plate cost."""

    required_permissions = {"get": perms.REPORTS_FOOD_COST}

    @extend_schema(responses=MatrixSerializer, operation_id="menu_engineering")
    def get(self, request: Request, location_id: str) -> Response:
        matrix = engineering.build_matrix(
            self.location, business_day(self.location, timezone.now())
        )
        return Response(MatrixSerializer(matrix, context={"currency": self.location.currency}).data)


class UpsellView(LocationAPIView):
    """POS-10: items that sell with what is on the check. Fast: cached pair table."""

    required_permissions = {"get": perms.ORDERS_CREATE}

    @extend_schema(
        parameters=[OpenApiParameter("item_ids", str, description="Comma-separated menu item ids")],
        responses=UpsellResponseSerializer,
        operation_id="menu_upsell",
    )
    def get(self, request: Request, location_id: str) -> Response:
        raw = request.query_params.get("item_ids", "")
        query = UpsellQuerySerializer(data={"item_ids": [p for p in raw.split(",") if p]})
        if not query.is_valid():
            raise errors.ValidationError(fields=query.errors)
        ids: list[UUID] = query.validated_data["item_ids"]
        enabled = upsell.upsell_enabled(self.location)
        found = upsell.suggestions_for(self.location, ids) if enabled else []
        return Response(
            UpsellResponseSerializer(
                {"enabled": enabled, "suggestions": found},
                context={"currency": self.location.currency},
            ).data
        )


class UpsellAcceptedView(LocationAPIView):
    """POS-10: the cashier tapped a suggestion; counts toward the acceptance rate."""

    required_permissions = {"post": perms.ORDERS_CREATE}

    @extend_schema(
        request=AcceptSerializer,
        responses={201: AcceptedSerializer},
        operation_id="menu_upsell_accepted",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(AcceptSerializer)
        _, created = upsell.record_acceptance(
            location=self.location,
            check_id=data["check_id"],
            item_id=data["item_id"],
            suggested_item_id=data["suggested_item_id"],
            actor=self.actor,
        )
        return Response({"recorded": created}, status=status.HTTP_201_CREATED)


class UpsellSettingsView(LocationAPIView):
    required_permissions = {"get": perms.MENU_VIEW, "put": perms.MENU_EDIT}

    @extend_schema(responses=UpsellSettingsSerializer, operation_id="menu_upsell_settings_get")
    def get(self, request: Request, location_id: str) -> Response:
        return Response({"upsell_enabled": upsell.upsell_enabled(self.location)})

    @extend_schema(
        request=UpsellSettingsSerializer,
        responses=UpsellSettingsSerializer,
        operation_id="menu_upsell_settings_put",
    )
    def put(self, request: Request, location_id: str) -> Response:
        data = self.validated(UpsellSettingsSerializer)
        row = upsell.set_upsell_enabled(
            location=self.location, enabled=data["upsell_enabled"], actor=self.actor
        )
        return Response({"upsell_enabled": row.upsell_enabled})


class DescriptionDraftView(LocationAPIView):
    """MNU-06: ask ORION to draft a new description. Creates a recommendation, changes nothing."""

    required_permissions = {"post": perms.MENU_EDIT}

    @extend_schema(
        request=None,
        responses={201: s.RecommendationSerializer},
        operation_id="menu_item_description_draft",
    )
    def post(self, request: Request, location_id: str, item_id: str) -> Response:
        rec = rewrite.draft_description(location=self.location, item_id=item_id, actor=self.actor)
        return Response(s.RecommendationSerializer(rec).data, status=status.HTTP_201_CREATED)
