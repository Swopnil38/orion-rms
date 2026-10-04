from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import selectors as accounts
from apps.accounts.sessions import PIN_LOCATION_KEY
from apps.core import errors
from apps.core.access import AUTHENTICATED
from apps.core.api.base import LocationAPIView
from apps.core.time import business_day

from .. import exports, selectors, services
from . import serializers as s

EXPENSES = "finance.expenses"
VIEW = "finance.view"
REPORTS_VIEW = "reports.view"
MAX_PERIOD_DAYS = 365
PERIOD = [
    OpenApiParameter("start", OpenApiTypes.DATE, required=False, description="First business day"),
    OpenApiParameter("end", OpenApiTypes.DATE, required=False, description="Last business day"),
]


def _date(request: Request, name: str) -> date | None:
    raw = request.query_params.get(name)
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise errors.ValidationError(fields={name: ["Use YYYY-MM-DD."]}) from None


def _period(request: Request, today: date) -> tuple[date, date]:
    """``start``/``end`` business days, inclusive; month to date by default."""
    start = _date(request, "start") or today.replace(day=1)
    end = _date(request, "end") or today
    if end < start:
        raise errors.ValidationError(fields={"end": ["The end is before the start."]})
    if (end - start).days > MAX_PERIOD_DAYS:
        raise errors.ValidationError(fields={"end": [f"Pick at most {MAX_PERIOD_DAYS + 1} days."]})
    return start, end


def _csv(body: str, filename: str) -> HttpResponse:
    response = HttpResponse(body, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Cache-Control"] = "no-store"
    return response


def eligible_locations(request: Request, permission: str) -> list[accounts.LocationAccess]:
    """Locations where the signed-in user holds ``permission`` (a PIN session only reaches the
    location of its device)."""
    user = request.user
    if not getattr(user, "is_authenticated", False):
        return []
    access = accounts.accessible_locations(user)  # type: ignore[arg-type]
    pin_location = request._request.session.get(PIN_LOCATION_KEY)
    if pin_location is not None:
        access = [a for a in access if str(a.location.id) == pin_location]
    return [a for a in access if permission in a.permissions]


# --- Operating expenses (FIN-05) -----------------------------------------------------------------


class ExpenseListView(LocationAPIView):
    required_permissions = {"get": EXPENSES, "post": EXPENSES}

    def ctx(self) -> dict[str, Any]:
        return {"currency": self.location.currency}

    @extend_schema(
        parameters=PERIOD, responses=s.ExpenseSerializer(many=True), operation_id="expenses_list"
    )
    def get(self, request: Request, location_id: str) -> Response:
        rows = selectors.expenses(
            self.location, start=_date(request, "start"), end=_date(request, "end")
        )
        return Response(s.ExpenseSerializer(rows, many=True, context=self.ctx()).data)

    @extend_schema(
        request=s.ExpenseWriteSerializer,
        responses={201: s.ExpenseSerializer},
        operation_id="expenses_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        expense = services.save_expense(
            location=self.location, data=self.validated(s.ExpenseWriteSerializer), actor=self.actor
        )
        return Response(
            s.ExpenseSerializer(expense, context=self.ctx()).data, status=status.HTTP_201_CREATED
        )


class ExpenseDetailView(LocationAPIView):
    required_permissions = {"patch": EXPENSES, "delete": EXPENSES}

    def ctx(self) -> dict[str, Any]:
        return {"currency": self.location.currency}

    @extend_schema(
        request=s.ExpenseWriteSerializer,
        responses=s.ExpenseSerializer,
        operation_id="expenses_update",
    )
    def patch(self, request: Request, location_id: str, expense_id: str) -> Response:
        expense = selectors.get_expense(self.location, expense_id)
        expense = services.save_expense(
            location=self.location,
            expense=expense,
            data=self.validated(s.ExpenseWriteSerializer, partial=True),
            actor=self.actor,
        )
        return Response(s.ExpenseSerializer(expense, context=self.ctx()).data)

    @extend_schema(request=None, responses={204: None}, operation_id="expenses_delete")
    def delete(self, request: Request, location_id: str, expense_id: str) -> Response:
        expense = selectors.get_expense(self.location, expense_id)
        services.void_expense(expense=expense, actor=self.actor)
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- P&L (FIN-05) --------------------------------------------------------------------------------


class PnLView(LocationAPIView):
    required_permissions = {"get": VIEW}

    @extend_schema(
        parameters=[*PERIOD, OpenApiParameter("export", str, enum=["csv"], required=False)],
        responses={200: s.PnLSerializer, (200, "text/csv"): OpenApiTypes.STR},
        operation_id="finance_pnl",
    )
    def get(self, request: Request, location_id: str) -> Response | HttpResponse:
        start, end = _period(request, business_day(self.location, timezone.now()))
        report = selectors.pnl(self.location, start, end)
        if request.query_params.get("export") == "csv":
            return _csv(exports.pnl_csv(report), f"pnl-{start}-{end}.csv")
        return Response(s.PnLSerializer(report, context={"currency": report.currency}).data)


class OrgPnLView(APIView):
    """Roll-up across the locations where the user may see the P&L (``finance.view``).

    ``organization`` is needed only when the user's locations span several organizations;
    ``locations`` (comma-separated ids) narrows the comparison.
    """

    required_permissions = {"get": AUTHENTICATED}

    @extend_schema(
        parameters=[
            *PERIOD,
            OpenApiParameter("organization", OpenApiTypes.UUID, required=False),
            OpenApiParameter("locations", str, required=False, description="Comma-separated"),
        ],
        responses=s.OrgPnLSerializer,
        operation_id="org_pnl",
    )
    def get(self, request: Request) -> Response:
        access = eligible_locations(request, VIEW)
        org_param = request.query_params.get("organization")
        if org_param:
            try:
                org_id = UUID(org_param)
            except ValueError:
                raise errors.ValidationError(fields={"organization": ["Invalid id."]}) from None
            access = [a for a in access if a.location.organization_id == org_id]
            if not access:
                raise errors.NotFound()
        if not access:
            raise errors.PermissionDenied("You cannot see the P&L for any location.")
        if len({a.location.organization_id for a in access}) > 1:
            raise errors.ValidationError(
                fields={"organization": ["You belong to several organizations; pick one."]}
            )
        raw = request.query_params.get("locations")
        if raw:
            try:
                wanted = {UUID(p) for p in raw.split(",") if p.strip()}
            except ValueError:
                raise errors.ValidationError(fields={"locations": ["Invalid id."]}) from None
            access = [a for a in access if a.location.id in wanted]
            if len(access) != len(wanted):
                raise errors.NotFound()
        first = access[0].location
        start, end = _period(request, business_day(first, timezone.now()))
        report = selectors.org_pnl(first.organization, [a.location for a in access], start, end)
        return Response(
            s.OrgPnLSerializer(report, context={"currency": report.total.currency}).data
        )


# --- Multi-location overview (R2) ----------------------------------------------------------------


class OrgOverviewView(APIView):
    """Today at every location where the user holds ``reports.view``."""

    required_permissions = {"get": AUTHENTICATED}

    @extend_schema(
        parameters=[OpenApiParameter("organization", OpenApiTypes.UUID, required=False)],
        responses=s.LocationOverviewSerializer(many=True),
        operation_id="org_overview",
    )
    def get(self, request: Request) -> Response:
        access = eligible_locations(request, REPORTS_VIEW)
        org_param = request.query_params.get("organization")
        if org_param:
            access = [a for a in access if str(a.location.organization_id) == org_param]
        rows = selectors.overview((a.location, a.permissions) for a in access)
        return Response(s.LocationOverviewSerializer(rows, many=True).data)
