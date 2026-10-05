from __future__ import annotations

from datetime import date
from typing import Any

from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts import selectors as accounts
from apps.core import errors
from apps.core.api.base import LocationAPIView
from apps.core.time import business_day

from .. import selectors, services
from . import serializers as s

SELF = "staff.self"
VIEW = "staff.view"
MANAGE = "staff.manage"
WAGES = "staff.wages"
DOCUMENTS = "staff.documents"
SCHEDULE = "staff.schedule"
APPROVE = "staff.approve_time"
WEEK = OpenApiParameter("week", OpenApiTypes.DATE, required=False, description="Monday")


def _date(raw: str | None, field: str) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise errors.ValidationError(fields={field: ["Use YYYY-MM-DD."]}) from None


class StaffBase(LocationAPIView):
    def ctx(self, **extra: Any) -> dict[str, Any]:
        return {"currency": self.location.currency, **extra}

    def this_week(self) -> date:
        today = business_day(self.location, timezone.now())
        return services.monday_of(today)

    def week_param(self) -> date:
        return _date(self.request.query_params.get("week"), "week") or self.this_week()

    def employee(self, member: Any) -> dict[str, Any]:
        uid = member.user.pk
        rates = None
        if self.has_perm(WAGES):
            rates = selectors.wage_rates(self.location, uid)
        return {
            "user_id": uid,
            "public_id": member.user.public_id,
            "name": member.user.full_name,
            "email": member.user.email,
            "roles": sorted(member.roles),
            "profile": selectors.profile(self.organization, uid),
            "wage_rates": rates,
            "certifications": selectors.certifications(self.organization, uid),
        }

    def me_body(self) -> Any:
        user = self.actor
        entry = selectors.open_entry(self.location, user.pk)
        upcoming = (
            selectors.shifts(self.location)
            .filter(user_id=user.pk, status="published", ends_at__gte=timezone.now())
            .select_related("user")
            .order_by("starts_at")[:14]
        )
        body = {
            "user_id": user.pk,
            "name": user.full_name,
            "roles": sorted(self.access.roles),
            "clocked_in": entry,
            "on_break": bool(entry and selectors.open_break(entry)),
            "upcoming_shifts": upcoming,
        }
        return s.MeSerializer(body, context=self.ctx()).data

    def week_body(self, week_start: date) -> dict[str, Any]:
        week = selectors.get_week(self.location, week_start)
        analysis = selectors.analyze_week(self.location, week_start)
        body = {
            "week_start": week_start,
            "published_at": week.published_at if week else None,
            "forecast_sales": week.forecast_sales if week else 0,
            "labor_cost": analysis.labor_cost,
            "labor_percent_bp": analysis.labor_percent_bp,
            "scheduled_minutes": analysis.scheduled_minutes,
            "shifts": selectors.week_shifts(self.location, week_start),
        }
        return s.WeekSerializer(body, context=self.ctx(conflicts=analysis.conflicts)).data


# --- Employees (STF-01) --------------------------------------------------------------------------


class EmployeeListView(StaffBase):
    required_permissions = {"get": VIEW}

    @extend_schema(responses=s.EmployeeSerializer(many=True), operation_id="staff_employees_list")
    def get(self, request: Request, location_id: str) -> Response:
        rows = [self.employee(m) for m in selectors.staff_at(self.location)]
        return Response(s.EmployeeSerializer(rows, many=True, context=self.ctx()).data)


class EmployeeDetailView(StaffBase):
    required_permissions = {"get": VIEW, "put": MANAGE}

    def _member(self, user_id: int) -> Any:
        user = accounts.get_staff_member(self.location, user_id)
        return accounts.StaffMember(
            user=user, roles=accounts.roles_at_location(user, self.location)
        )

    @extend_schema(responses=s.EmployeeSerializer, operation_id="staff_employees_retrieve")
    def get(self, request: Request, location_id: str, user_id: int) -> Response:
        return Response(
            s.EmployeeSerializer(self.employee(self._member(user_id)), context=self.ctx()).data
        )

    @extend_schema(
        request=s.ProfileSerializer,
        responses=s.EmployeeSerializer,
        operation_id="staff_profile_update",
    )
    def put(self, request: Request, location_id: str, user_id: int) -> Response:
        services.save_profile(
            location=self.location, user_id=user_id, data=self.validated(s.ProfileSerializer)
        )
        return Response(
            s.EmployeeSerializer(self.employee(self._member(user_id)), context=self.ctx()).data
        )


class WageRateView(StaffBase):
    required_permissions = {"post": WAGES}

    @extend_schema(
        request=s.WageRateSerializer,
        responses={201: s.WageRateSerializer},
        operation_id="staff_wages_set",
    )
    def post(self, request: Request, location_id: str, user_id: int) -> Response:
        rate = services.set_wage_rate(
            location=self.location,
            user_id=user_id,
            actor=self.actor,
            **self.validated(s.WageRateSerializer),
        )
        return Response(
            s.WageRateSerializer(rate, context=self.ctx()).data, status=status.HTTP_201_CREATED
        )


class CertificationListView(StaffBase):
    required_permissions = {"post": MANAGE}

    @extend_schema(
        request=s.CertificationSerializer,
        responses={201: s.CertificationSerializer},
        operation_id="staff_certifications_create",
    )
    def post(self, request: Request, location_id: str, user_id: int) -> Response:
        cert = services.save_certification(
            location=self.location, user_id=user_id, data=self.validated(s.CertificationSerializer)
        )
        return Response(s.CertificationSerializer(cert).data, status=status.HTTP_201_CREATED)


class CertificationDetailView(StaffBase):
    required_permissions = {"put": MANAGE, "delete": MANAGE}

    def _cert(self, cert_id: str) -> Any:
        cert = selectors.get_certification(self.organization, cert_id)
        accounts.get_staff_member(self.location, cert.user_id)  # must work here
        return cert

    @extend_schema(
        request=s.CertificationSerializer,
        responses=s.CertificationSerializer,
        operation_id="staff_certifications_update",
    )
    def put(self, request: Request, location_id: str, cert_id: str) -> Response:
        cert = self._cert(cert_id)
        cert = services.save_certification(
            location=self.location,
            user_id=cert.user_id,
            cert=cert,
            data=self.validated(s.CertificationSerializer),
        )
        return Response(s.CertificationSerializer(cert).data)

    @extend_schema(responses={204: None}, operation_id="staff_certifications_delete")
    def delete(self, request: Request, location_id: str, cert_id: str) -> Response:
        services.delete_certification(cert=self._cert(cert_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class DocumentListView(StaffBase):
    required_permissions = {"get": DOCUMENTS, "post": DOCUMENTS}
    parser_classes = [MultiPartParser]

    @extend_schema(responses=s.DocumentSerializer(many=True), operation_id="staff_documents_list")
    def get(self, request: Request, location_id: str, user_id: int) -> Response:
        accounts.get_staff_member(self.location, user_id)
        docs = selectors.documents(self.organization, user_id)
        return Response(s.DocumentSerializer(docs, many=True).data)

    @extend_schema(
        request={"multipart/form-data": s.DocumentUploadSerializer},
        responses={201: s.DocumentSerializer},
        operation_id="staff_documents_upload",
    )
    def post(self, request: Request, location_id: str, user_id: int) -> Response:
        data = self.validated(s.DocumentUploadSerializer)
        upload = data["file"]
        doc = services.upload_document(
            location=self.location,
            user_id=user_id,
            name=data.get("name") or upload.name,
            content_type=upload.content_type or "",
            data=upload.read(),
            actor=self.actor,
        )
        return Response(s.DocumentSerializer(doc).data, status=status.HTTP_201_CREATED)


class DocumentDetailView(StaffBase):
    required_permissions = {"get": DOCUMENTS, "delete": DOCUMENTS}

    def _doc(self, document_id: str) -> Any:
        doc = selectors.get_document(self.organization, document_id)
        accounts.get_staff_member(self.location, doc.user_id)
        return doc

    @extend_schema(
        responses={(200, "application/octet-stream"): OpenApiTypes.BINARY},
        operation_id="staff_documents_download",
    )
    def get(self, request: Request, location_id: str, document_id: str) -> HttpResponse:
        doc = self._doc(document_id)
        data = services.read_document(location=self.location, document=doc, actor=self.actor)
        response = HttpResponse(data, content_type=doc.content_type)
        response["Content-Disposition"] = 'attachment; filename="document"'
        response["Cache-Control"] = "no-store"
        return response

    @extend_schema(responses={204: None}, operation_id="staff_documents_delete")
    def delete(self, request: Request, location_id: str, document_id: str) -> Response:
        services.delete_document(
            location=self.location, document=self._doc(document_id), actor=self.actor
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class LaborSettingsView(StaffBase):
    required_permissions = {"get": VIEW, "put": MANAGE}

    @extend_schema(responses=s.LaborSettingsSerializer, operation_id="staff_labor_settings")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(s.LaborSettingsSerializer(selectors.labor_settings(self.location)).data)

    @extend_schema(
        request=s.LaborSettingsSerializer,
        responses=s.LaborSettingsSerializer,
        operation_id="staff_labor_settings_update",
    )
    def put(self, request: Request, location_id: str) -> Response:
        updated = services.update_labor_settings(
            location=self.location,
            data=self.validated(s.LaborSettingsSerializer, partial=True),
            actor=self.actor,
        )
        return Response(s.LaborSettingsSerializer(updated).data)


# --- Me (Staff app) ------------------------------------------------------------------------------


class MeView(StaffBase):
    required_permissions = {"get": SELF}

    @extend_schema(responses=s.MeSerializer, operation_id="staff_me")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(self.me_body())


class MyAvailabilityView(StaffBase):
    required_permissions = {"get": SELF, "put": SELF}

    @extend_schema(
        responses=s.AvailabilityRowSerializer(many=True), operation_id="staff_my_availability"
    )
    def get(self, request: Request, location_id: str) -> Response:
        rows = selectors.availability(self.location, self.actor.pk)
        return Response(s.AvailabilityRowSerializer(rows, many=True).data)

    @extend_schema(
        request=s.AvailabilityWriteSerializer,
        responses=s.AvailabilityRowSerializer(many=True),
        operation_id="staff_my_availability_set",
    )
    def put(self, request: Request, location_id: str) -> Response:
        rows = services.set_availability(
            location=self.location,
            user_id=self.actor.pk,
            rows=self.validated(s.AvailabilityWriteSerializer)["rows"],
        )
        return Response(s.AvailabilityRowSerializer(rows, many=True).data)


class TimeOffListView(StaffBase):
    """Staff see their own requests; schedulers see everyone's (``?all=true``)."""

    required_permissions = {"get": SELF, "post": SELF}

    @extend_schema(
        parameters=[OpenApiParameter("all", bool, required=False)],
        responses=s.TimeOffSerializer(many=True),
        operation_id="staff_time_off_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        everyone = request.query_params.get("all") in ("1", "true")
        if everyone and not self.has_perm(SCHEDULE):
            raise errors.PermissionDenied()
        qs = selectors.time_off(self.location, user_id=None if everyone else self.actor.pk)
        return Response(s.TimeOffSerializer(qs.select_related("user"), many=True).data)

    @extend_schema(
        request=s.TimeOffSerializer,
        responses={201: s.TimeOffSerializer},
        operation_id="staff_time_off_request",
    )
    def post(self, request: Request, location_id: str) -> Response:
        req = services.request_time_off(
            location=self.location, user=self.actor, **self.validated(s.TimeOffSerializer)
        )
        return Response(s.TimeOffSerializer(req).data, status=status.HTTP_201_CREATED)


class TimeOffDecisionView(StaffBase):
    required_permissions = {"post": SCHEDULE}

    @extend_schema(
        request=s.DecisionSerializer,
        responses=s.TimeOffSerializer,
        operation_id="staff_time_off_decide",
    )
    def post(self, request: Request, location_id: str, request_id: str) -> Response:
        req = selectors.get_time_off(self.location, request_id)
        req = services.decide_time_off(
            request=req, approve=self.validated(s.DecisionSerializer)["approve"], actor=self.actor
        )
        return Response(s.TimeOffSerializer(req).data)


class TimeOffCancelView(StaffBase):
    required_permissions = {"post": SELF}

    @extend_schema(
        request=None, responses=s.TimeOffSerializer, operation_id="staff_time_off_cancel"
    )
    def post(self, request: Request, location_id: str, request_id: str) -> Response:
        req = selectors.get_time_off(self.location, request_id)
        return Response(
            s.TimeOffSerializer(services.cancel_time_off(request=req, user=self.actor)).data
        )


# --- Schedule (STF-03) ---------------------------------------------------------------------------


class ScheduleView(StaffBase):
    """The week grid with conflicts and projected labor. Staff see the published week only."""

    required_permissions = {"get": SELF}

    @extend_schema(parameters=[WEEK], responses=s.WeekSerializer, operation_id="staff_schedule")
    def get(self, request: Request, location_id: str) -> Response:
        week_start = self.week_param()
        body = self.week_body(week_start)
        if not self.has_perm(SCHEDULE):
            body["shifts"] = [x for x in body["shifts"] if x["status"] == "published"]
            for x in body["shifts"]:
                x["conflicts"] = []
            body["labor_cost"] = None
            body["labor_percent_bp"] = None
            body["forecast_sales"] = None
        return Response(body)


class ScheduleActionView(StaffBase):
    required_permissions = {"post": SCHEDULE}

    @extend_schema(request=s.WeekRefSerializer, responses=s.WeekSerializer)
    def post(self, request: Request, location_id: str, action: str) -> Response:
        if action == "copy":
            data = self.validated(s.CopyWeekSerializer)
            services.copy_week(
                location=self.location,
                from_week=data["from_week"],
                to_week=data["to_week"],
                actor=self.actor,
            )
            return Response(self.week_body(data["to_week"]))
        if action == "forecast":
            data = self.validated(s.ForecastSerializer)
            services.set_forecast(
                location=self.location,
                week_start=data["week"],
                forecast_sales=data["forecast_sales"],
            )
            return Response(self.week_body(data["week"]))
        week = self.validated(s.WeekRefSerializer)["week"]
        if action == "publish":
            services.publish_week(location=self.location, week_start=week, actor=self.actor)
        else:
            services.apply_templates(location=self.location, week_start=week, actor=self.actor)
        return Response(self.week_body(week))


class ScheduleCopyView(ScheduleActionView):
    """Same behaviour as ``ScheduleActionView``; declares the copy request shape in the schema."""

    @extend_schema(
        request=s.CopyWeekSerializer, responses=s.WeekSerializer, operation_id="staff_schedule_copy"
    )
    def post(self, request: Request, location_id: str, action: str) -> Response:
        return super().post(request, location_id, action)


class ScheduleForecastView(ScheduleActionView):
    """Same behaviour as ``ScheduleActionView``; declares the forecast request shape."""

    @extend_schema(
        request=s.ForecastSerializer,
        responses=s.WeekSerializer,
        operation_id="staff_schedule_forecast",
    )
    def post(self, request: Request, location_id: str, action: str) -> Response:
        return super().post(request, location_id, action)


class ShiftListView(StaffBase):
    required_permissions = {"post": SCHEDULE}

    @extend_schema(
        request=s.ShiftSerializer,
        responses={201: s.ShiftSerializer},
        operation_id="staff_shifts_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        shift = services.save_shift(
            location=self.location, data=self.validated(s.ShiftSerializer), actor=self.actor
        )
        return Response(s.ShiftSerializer(shift).data, status=status.HTTP_201_CREATED)


class ShiftDetailView(StaffBase):
    required_permissions = {"put": SCHEDULE, "delete": SCHEDULE}

    @extend_schema(
        request=s.ShiftSerializer, responses=s.ShiftSerializer, operation_id="staff_shifts_update"
    )
    def put(self, request: Request, location_id: str, shift_id: str) -> Response:
        shift = selectors.get_shift(self.location, shift_id)
        shift = services.save_shift(
            location=self.location,
            shift=shift,
            actor=self.actor,
            data=self.validated(s.ShiftSerializer, partial=True),
        )
        return Response(s.ShiftSerializer(shift).data)

    @extend_schema(responses={204: None}, operation_id="staff_shifts_delete")
    def delete(self, request: Request, location_id: str, shift_id: str) -> Response:
        services.delete_shift(shift=selectors.get_shift(self.location, shift_id), actor=self.actor)
        return Response(status=status.HTTP_204_NO_CONTENT)


class TemplateListView(StaffBase):
    required_permissions = {"get": SCHEDULE, "post": SCHEDULE}

    @extend_schema(responses=s.TemplateSerializer(many=True), operation_id="staff_templates_list")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(s.TemplateSerializer(selectors.templates(self.location), many=True).data)

    @extend_schema(
        request=s.TemplateSerializer,
        responses={201: s.TemplateSerializer},
        operation_id="staff_templates_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        t = services.save_template(
            location=self.location, data=self.validated(s.TemplateSerializer)
        )
        return Response(s.TemplateSerializer(t).data, status=status.HTTP_201_CREATED)


class TemplateDetailView(StaffBase):
    required_permissions = {"put": SCHEDULE, "delete": SCHEDULE}

    @extend_schema(
        request=s.TemplateSerializer,
        responses=s.TemplateSerializer,
        operation_id="staff_templates_update",
    )
    def put(self, request: Request, location_id: str, template_id: str) -> Response:
        t = selectors.get_template(self.location, template_id)
        t = services.save_template(
            location=self.location, template=t, data=self.validated(s.TemplateSerializer)
        )
        return Response(s.TemplateSerializer(t).data)

    @extend_schema(responses={204: None}, operation_id="staff_templates_delete")
    def delete(self, request: Request, location_id: str, template_id: str) -> Response:
        selectors.get_template(self.location, template_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Swaps (STF-04) ------------------------------------------------------------------------------


class SwapListView(StaffBase):
    required_permissions = {"get": SELF}

    @extend_schema(responses=s.SwapSerializer(many=True), operation_id="staff_swaps_list")
    def get(self, request: Request, location_id: str) -> Response:
        qs = selectors.swaps(self.location).filter(status__in=("offered", "claimed"))
        return Response(s.SwapSerializer(qs, many=True).data)


class ShiftOfferView(StaffBase):
    required_permissions = {"post": SELF}

    @extend_schema(request=None, responses={201: s.SwapSerializer})
    def post(self, request: Request, location_id: str, shift_id: str, action: str) -> Response:
        shift = selectors.get_shift(self.location, shift_id)
        if action == "offer":
            swap = services.offer_shift(shift=shift, actor=self.actor)
        else:
            swap = services.claim(location=self.location, actor=self.actor, shift=shift)
        return Response(s.SwapSerializer(swap).data, status=status.HTTP_201_CREATED)


class SwapActionView(StaffBase):
    required_permissions = {"post": SELF}

    @extend_schema(request=s.DecisionSerializer, responses=s.SwapSerializer)
    def post(self, request: Request, location_id: str, swap_id: str, action: str) -> Response:
        swap = selectors.get_swap(self.location, swap_id)
        if action == "claim":
            swap = services.claim(location=self.location, actor=self.actor, swap=swap)
        elif action == "cancel":
            swap = services.cancel_swap(swap=swap, actor=self.actor)
        else:
            if not self.has_perm(SCHEDULE):
                raise errors.PermissionDenied()
            swap = services.decide_swap(
                swap=swap, approve=self.validated(s.DecisionSerializer)["approve"], actor=self.actor
            )
        return Response(s.SwapSerializer(swap).data)


class SwapNoBodyActionView(SwapActionView):
    """Claim and cancel take no body; this only declares that in the schema."""

    @extend_schema(request=None, responses=s.SwapSerializer)
    def post(self, request: Request, location_id: str, swap_id: str, action: str) -> Response:
        return super().post(request, location_id, swap_id, action)


# --- Time clock (STF-05) -------------------------------------------------------------------------


class ClockView(StaffBase):
    required_permissions = {"post": SELF}
    throttle_scope = "pin"

    @extend_schema(request=s.ClockSerializer, responses=s.MeSerializer, operation_id="staff_clock")
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.ClockSerializer)
        user = self.actor
        action = data["action"]
        if action == "in":
            device = getattr(request._request, "device", None)
            on_pos = (
                device is not None
                and device.kind == "pos"
                and device.location_id == self.location.id
            )
            role = data.get("role") or next(iter(sorted(self.access.roles)), "")
            services.clock_in(
                location=self.location,
                user=user,
                role=role,
                source="pos" if on_pos else "app",
                lat=data.get("lat"),
                lng=data.get("lng"),
                approval_token=data.get("approval_token") or None,
            )
        elif action == "out":
            services.clock_out(location=self.location, user=user)
        elif action == "break_start":
            services.start_break(location=self.location, user=user, paid=data["paid"])
        else:
            services.end_break(location=self.location, user=user)
        return Response(self.me_body())


class TimeEntryListView(StaffBase):
    required_permissions = {"get": APPROVE, "post": APPROVE}

    @extend_schema(
        parameters=[OpenApiParameter("day", OpenApiTypes.DATE, required=False)],
        responses=s.TimeEntrySerializer(many=True),
        operation_id="staff_time_entries_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        day = _date(request.query_params.get("day"), "day") or business_day(
            self.location, timezone.now()
        )
        qs = selectors.entries(self.location).filter(business_day=day).select_related("user")
        return Response(s.TimeEntrySerializer(qs.order_by("clock_in"), many=True).data)

    @extend_schema(
        request=s.TimeEntryAddSerializer,
        responses={201: s.TimeEntrySerializer},
        operation_id="staff_time_entries_add",
    )
    def post(self, request: Request, location_id: str) -> Response:
        entry = services.add_entry(
            location=self.location, actor=self.actor, **self.validated(s.TimeEntryAddSerializer)
        )
        return Response(
            s.TimeEntrySerializer(selectors.get_entry(self.location, entry.id)).data,
            status=status.HTTP_201_CREATED,
        )


class TimeEntryDetailView(StaffBase):
    required_permissions = {"patch": APPROVE}

    @extend_schema(
        request=s.TimeEntryEditSerializer,
        responses=s.TimeEntrySerializer,
        operation_id="staff_time_entries_edit",
    )
    def patch(self, request: Request, location_id: str, entry_id: str) -> Response:
        entry = selectors.get_entry(self.location, entry_id)
        data = self.validated(s.TimeEntryEditSerializer, partial=True)
        reason = data.pop("reason", "")
        services.edit_entry(entry=entry, data=data, reason=reason, actor=self.actor)
        return Response(s.TimeEntrySerializer(selectors.get_entry(self.location, entry_id)).data)


class TimesheetView(StaffBase):
    required_permissions = {"get": APPROVE}

    @extend_schema(
        parameters=[WEEK],
        responses=s.TimesheetRowSerializer(many=True),
        operation_id="staff_timesheet",
    )
    def get(self, request: Request, location_id: str) -> Response:
        rows = selectors.timesheet(self.location, self.week_param())
        return Response(s.TimesheetRowSerializer(rows, many=True, context=self.ctx()).data)
