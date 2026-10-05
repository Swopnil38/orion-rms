from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts import selectors as accounts
from apps.core import errors
from apps.core.api.base import LocationAPIView
from apps.core.time import business_day

from .. import exports, selectors
from . import serializers as s

VIEW = "reports.view"
SELF = "reports.self"
WAGES = "staff.wages"
FOOD_COST = "reports.food_cost"
DAY = OpenApiParameter("day", OpenApiTypes.DATE, required=False, description="Business day")
WEEK = OpenApiParameter("week", OpenApiTypes.DATE, required=False, description="Monday")
PERIOD = [
    OpenApiParameter("start", OpenApiTypes.DATE, required=False, description="First business day"),
    OpenApiParameter("end", OpenApiTypes.DATE, required=False, description="Last business day"),
]
MAX_PERIOD_DAYS = 365


class ReportBase(LocationAPIView):
    def ctx(self) -> dict[str, Any]:
        return {"currency": self.location.currency}

    def param_date(self, name: str) -> date | None:
        raw = self.request.query_params.get(name)
        if not raw:
            return None
        try:
            return date.fromisoformat(raw)
        except ValueError:
            raise errors.ValidationError(fields={name: ["Use YYYY-MM-DD."]}) from None

    def today(self) -> date:
        return business_day(self.location, timezone.now())

    def day(self) -> date:
        return self.param_date("day") or self.today()

    def week(self) -> date:
        found = self.param_date("week")
        if found is None:
            today = self.today()
            return today - timedelta(days=today.weekday())
        if found.weekday() != 0:
            raise errors.ValidationError(fields={"week": ["Pick a Monday."]})
        return found

    def period(self) -> tuple[date, date]:
        """``start``/``end`` business days, inclusive. Defaults: month to date."""
        today = self.today()
        start = self.param_date("start") or today.replace(day=1)
        end = self.param_date("end") or today
        if end < start:
            raise errors.ValidationError(fields={"end": ["The end is before the start."]})
        if (end - start).days > MAX_PERIOD_DAYS:
            raise errors.ValidationError(
                fields={"end": [f"Pick at most {MAX_PERIOD_DAYS + 1} days."]}
            )
        return start, end

    def csv(self, body: str, filename: str) -> HttpResponse:
        response = HttpResponse(body, content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        response["Cache-Control"] = "no-store"
        return response


class EndOfDayView(ReportBase):
    required_permissions = {"get": VIEW}

    @extend_schema(parameters=[DAY], responses=s.EndOfDaySerializer, operation_id="reports_eod")
    def get(self, request: Request, location_id: str) -> Response:
        report = selectors.end_of_day(self.location, self.day())
        return Response(s.EndOfDaySerializer(report, context=self.ctx()).data)


class EndOfDayCsvView(ReportBase):
    required_permissions = {"get": VIEW}

    @extend_schema(
        parameters=[
            DAY,
            OpenApiParameter("section", str, enum=list(exports.EOD_SECTIONS), required=False),
        ],
        responses={(200, "text/csv"): OpenApiTypes.STR},
        operation_id="reports_eod_csv",
    )
    def get(self, request: Request, location_id: str) -> HttpResponse:
        section = request.query_params.get("section", "summary")
        if section not in exports.EOD_SECTIONS:
            raise errors.ValidationError(fields={"section": ["Unknown section."]})
        day = self.day()
        report = selectors.end_of_day(self.location, day)
        return self.csv(exports.eod_csv(report, section), f"eod-{day}-{section}.csv")


class EndOfDayPdfView(ReportBase):
    required_permissions = {"get": VIEW}

    @extend_schema(
        parameters=[DAY],
        responses={(200, "application/pdf"): OpenApiTypes.BINARY},
        operation_id="reports_eod_pdf",
    )
    def get(self, request: Request, location_id: str) -> HttpResponse:
        day = self.day()
        pdf = exports.eod_pdf(selectors.end_of_day(self.location, day))
        response = HttpResponse(pdf, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="eod-{day}.pdf"'
        response["Cache-Control"] = "no-store"
        return response


class ShiftReportView(ReportBase):
    """Your own shift report. Managers may pass ``user_id`` to see anyone's."""

    required_permissions = {"get": SELF}

    @extend_schema(
        parameters=[DAY, OpenApiParameter("user_id", int, required=False)],
        responses=s.ShiftReportSerializer,
        operation_id="reports_shift",
    )
    def get(self, request: Request, location_id: str) -> Response:

        user = self.actor
        raw = request.query_params.get("user_id")
        if raw and raw != str(user.pk):
            if not self.has_perm(VIEW):
                raise errors.PermissionDenied()
            if not raw.isdigit():
                raise errors.ValidationError(fields={"user_id": ["Invalid id."]})
            user = accounts.get_staff_member(self.location, int(raw))
        report = selectors.shift_report(self.location, user, self.day())
        return Response(s.ShiftReportSerializer(report, context=self.ctx()).data)


class DashboardView(ReportBase):
    required_permissions = {"get": VIEW}

    @extend_schema(responses=s.DashboardSerializer, operation_id="reports_dashboard")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(
            s.DashboardSerializer(selectors.dashboard(self.location), context=self.ctx()).data
        )


class TrendView(ReportBase):
    required_permissions = {"get": VIEW}

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "days",
                OpenApiTypes.INT,
                required=False,
                description=(
                    f"Business days to include, ending today "
                    f"({selectors.TREND_MIN_DAYS}-{selectors.TREND_MAX_DAYS}, default 14)"
                ),
            )
        ],
        responses=s.TrendSerializer,
        operation_id="reports_trend",
    )
    def get(self, request: Request, location_id: str) -> Response:
        raw = request.query_params.get("days", "14")
        try:
            days = int(raw)
        except ValueError:
            days = 0
        if not selectors.TREND_MIN_DAYS <= days <= selectors.TREND_MAX_DAYS:
            raise errors.ValidationError(
                fields={
                    "days": [
                        f"Pick between {selectors.TREND_MIN_DAYS} and {selectors.TREND_MAX_DAYS}."
                    ]
                }
            )
        return Response(
            s.TrendSerializer(selectors.trend(self.location, days=days), context=self.ctx()).data
        )


class TipPoolView(ReportBase):
    required_permissions = {"get": VIEW}

    @extend_schema(
        parameters=[WEEK, OpenApiParameter("export", str, enum=["csv"], required=False)],
        responses={200: s.TipPoolSerializer, (200, "text/csv"): OpenApiTypes.STR},
        operation_id="reports_tips",
    )
    def get(self, request: Request, location_id: str) -> Response | HttpResponse:
        week = self.week()
        pool = selectors.tip_pool(self.location, week, week + timedelta(days=7))
        if request.query_params.get("export") == "csv":
            return self.csv(exports.tips_csv(pool), f"tips-{week}.csv")
        return Response(s.TipPoolSerializer(pool, context=self.ctx()).data)


class FoodCostView(ReportBase):
    """FIN-04: theoretical vs actual food cost % and variance by ingredient."""

    required_permissions = {"get": FOOD_COST}

    @extend_schema(
        parameters=[*PERIOD, OpenApiParameter("export", str, enum=["csv"], required=False)],
        responses={200: s.FoodCostSerializer, (200, "text/csv"): OpenApiTypes.STR},
        operation_id="reports_food_cost",
    )
    def get(self, request: Request, location_id: str) -> Response | HttpResponse:
        start, end = self.period()
        report = selectors.food_cost(self.location, start, end)
        if request.query_params.get("export") == "csv":
            return self.csv(exports.food_cost_csv(report), f"food-cost-{start}-{end}.csv")
        return Response(s.FoodCostSerializer(report, context=self.ctx()).data)


class PayrollExportView(ReportBase):
    required_permissions = {"get": WAGES}

    @extend_schema(
        parameters=[
            WEEK,
            OpenApiParameter("preset", str, enum=list(exports.PAYROLL_PRESETS), required=False),
        ],
        responses={(200, "text/csv"): OpenApiTypes.STR},
        operation_id="reports_payroll_csv",
    )
    def get(self, request: Request, location_id: str) -> HttpResponse:
        preset = request.query_params.get("preset", "generic")
        if preset not in exports.PAYROLL_PRESETS:
            raise errors.ValidationError(fields={"preset": ["Use generic, gusto or adp."]})
        week = self.week()
        rows = selectors.payroll(self.location, week)
        return self.csv(exports.payroll_csv(rows, preset), f"payroll-{week}-{preset}.csv")
