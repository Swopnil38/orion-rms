from __future__ import annotations

from datetime import date
from typing import Any

from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core import errors
from apps.core.api.base import LocationAPIView
from apps.core.time import business_day

from .. import selectors, services
from ..models import WaitlistStatus
from . import serializers as s

VIEW = "floor.view"
EDIT_PLAN = "floor.edit_plan"
RESERVATIONS = "floor.manage_reservations"
SEAT = "floor.seat"


def _parse_day(raw: str | None, location: Any) -> date:
    if not raw:
        return business_day(location, timezone.now())
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise errors.ValidationError(fields={"day": ["Use YYYY-MM-DD."]}) from None


class FloorBase(LocationAPIView):
    def floor_body(self) -> dict[str, Any]:
        window = services.settings_for(self.location).upcoming_window_minutes
        body = {
            "plans": selectors.floor_plans(self.location),
            "sections": selectors.sections(self.location),
            "tables": selectors.floor_state(
                self.location, at=timezone.now(), window_minutes=window
            ),
        }
        return s.FloorSerializer(body).data

    def reservation_body(self, reservation_id: Any) -> dict[str, Any]:
        reservation = selectors.get_reservation(self.location, reservation_id)
        return s.ReservationSerializer(reservation).data


# --- Plan editor (FOH-01) ----------------------------------------------------------------------


class FloorView(FloorBase):
    """The live floor (FOH-02): every table with its state, party, server and next booking."""

    required_permissions = {"get": VIEW}

    @extend_schema(responses=s.FloorSerializer, operation_id="floor_retrieve")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(self.floor_body())


class FloorPlanListView(FloorBase):
    required_permissions = {"post": EDIT_PLAN}

    @extend_schema(
        request=s.FloorPlanSerializer,
        responses={201: s.FloorPlanSerializer},
        operation_id="floor_plans_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        plan = services.save_floor_plan(
            location=self.location, **self.validated(s.FloorPlanSerializer)
        )
        return Response(s.FloorPlanSerializer(plan).data, status=status.HTTP_201_CREATED)


class FloorPlanDetailView(FloorBase):
    required_permissions = {"put": EDIT_PLAN, "delete": EDIT_PLAN}

    @extend_schema(
        request=s.FloorPlanSerializer,
        responses=s.FloorPlanSerializer,
        operation_id="floor_plans_update",
    )
    def put(self, request: Request, location_id: str, plan_id: str) -> Response:
        plan = selectors.get_floor_plan(self.location, plan_id)
        plan = services.save_floor_plan(
            location=self.location, plan=plan, **self.validated(s.FloorPlanSerializer)
        )
        return Response(s.FloorPlanSerializer(plan).data)

    @extend_schema(responses={204: None}, operation_id="floor_plans_archive")
    def delete(self, request: Request, location_id: str, plan_id: str) -> Response:
        plan = selectors.get_floor_plan(self.location, plan_id)
        services.save_layout(plan=plan, tables=[])
        services.archive(obj=plan)
        return Response(status=status.HTTP_204_NO_CONTENT)


class FloorPlanLayoutView(FloorBase):
    required_permissions = {"put": EDIT_PLAN}

    @extend_schema(
        request=s.LayoutWriteSerializer,
        responses=s.FloorSerializer,
        operation_id="floor_plans_save_layout",
    )
    def put(self, request: Request, location_id: str, plan_id: str) -> Response:
        plan = selectors.get_floor_plan(self.location, plan_id)
        services.save_layout(plan=plan, tables=self.validated(s.LayoutWriteSerializer)["tables"])
        return Response(self.floor_body())


class SectionListView(FloorBase):
    required_permissions = {"post": EDIT_PLAN}

    @extend_schema(
        request=s.SectionSerializer,
        responses={201: s.SectionSerializer},
        operation_id="floor_sections_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        section = services.save_section(
            location=self.location, **self.validated(s.SectionSerializer)
        )
        return Response(s.SectionSerializer(section).data, status=status.HTTP_201_CREATED)


class SectionDetailView(FloorBase):
    required_permissions = {"put": EDIT_PLAN, "delete": EDIT_PLAN}

    @extend_schema(
        request=s.SectionSerializer,
        responses=s.SectionSerializer,
        operation_id="floor_sections_update",
    )
    def put(self, request: Request, location_id: str, section_id: str) -> Response:
        section = selectors.get_section(self.location, section_id)
        section = services.save_section(
            location=self.location, section=section, **self.validated(s.SectionSerializer)
        )
        return Response(s.SectionSerializer(section).data)

    @extend_schema(responses={204: None}, operation_id="floor_sections_archive")
    def delete(self, request: Request, location_id: str, section_id: str) -> Response:
        services.archive(obj=selectors.get_section(self.location, section_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Seating (FOH-02, POS-02) ------------------------------------------------------------------


class SeatingListView(FloorBase):
    required_permissions = {"post": SEAT}

    @extend_schema(
        request=s.SeatWriteSerializer,
        responses={201: s.SeatingSerializer},
        operation_id="floor_seat",
    )
    def post(self, request: Request, location_id: str) -> Response:
        seating = services.seat(
            location=self.location, actor=self.actor, **self.validated(s.SeatWriteSerializer)
        )
        return Response(s.SeatingSerializer(seating).data, status=status.HTTP_201_CREATED)


class SeatingDetailView(FloorBase):
    required_permissions = {"patch": SEAT}

    @extend_schema(
        request=s.SeatingUpdateSerializer,
        responses=s.SeatingSerializer,
        operation_id="floor_seatings_update",
    )
    def patch(self, request: Request, location_id: str, seating_id: str) -> Response:
        data = self.validated(s.SeatingUpdateSerializer, partial=True)
        seating = selectors.get_seating(self.location, seating_id)
        if "merge_seating_id" in data:
            seating = services.merge_seatings(
                location=self.location, into_id=seating.id, from_id=data["merge_seating_id"]
            )
        if "table_ids" in data:
            seating = services.move_seating(
                seating_id=seating.id, location=self.location, table_ids=data["table_ids"]
            )
        if "server_id" in data:
            seating = services.set_server(
                seating_id=seating.id, location=self.location, server_id=data["server_id"]
            )
        return Response(s.SeatingSerializer(selectors.get_seating(self.location, seating.id)).data)


class SeatingClearView(FloorBase):
    """The party left without a check (or the host clears the table)."""

    required_permissions = {"post": SEAT}

    @extend_schema(request=None, responses=s.SeatingSerializer, operation_id="floor_seatings_clear")
    def post(self, request: Request, location_id: str, seating_id: str) -> Response:
        seating = services.close_seating(
            seating_id=selectors.get_seating(self.location, seating_id).id, location=self.location
        )
        return Response(s.SeatingSerializer(seating).data)


class TableCleanView(FloorBase):
    """The busser taps the table: Needs cleaning → Available (J-01 step 8)."""

    required_permissions = {"post": SEAT}

    @extend_schema(
        request=None, responses=s.FloorSerializer, operation_id="floor_tables_mark_clean"
    )
    def post(self, request: Request, location_id: str, table_id: str) -> Response:
        services.mark_table_clean(table=selectors.get_table(self.location, table_id))
        return Response(self.floor_body())


# --- Reservations (FOH-03) ---------------------------------------------------------------------


class ReservationListView(FloorBase):
    required_permissions = {"get": VIEW, "post": RESERVATIONS}

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "day", str, required=False, description="Business day YYYY-MM-DD; default today"
            )
        ],
        responses=s.ReservationSerializer(many=True),
        operation_id="reservations_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        day = _parse_day(request.query_params.get("day"), self.location)
        return Response(
            s.ReservationSerializer(
                selectors.reservations_for_day(self.location, day), many=True
            ).data
        )

    @extend_schema(
        request=s.ReservationWriteSerializer,
        responses={201: s.ReservationSerializer},
        operation_id="reservations_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        reservation = services.create_reservation(
            location=self.location,
            data=self.validated(s.ReservationWriteSerializer),
            actor=self.actor,
        )
        return Response(self.reservation_body(reservation.id), status=status.HTTP_201_CREATED)


class ReservationDetailView(FloorBase):
    required_permissions = {"get": VIEW, "patch": RESERVATIONS}

    @extend_schema(responses=s.ReservationSerializer, operation_id="reservations_retrieve")
    def get(self, request: Request, location_id: str, reservation_id: str) -> Response:
        return Response(self.reservation_body(reservation_id))

    @extend_schema(
        request=s.ReservationUpdateSerializer,
        responses=s.ReservationSerializer,
        operation_id="reservations_update",
    )
    def patch(self, request: Request, location_id: str, reservation_id: str) -> Response:
        reservation = selectors.get_reservation(self.location, reservation_id)
        services.update_reservation(
            reservation=reservation,
            data=self.validated(s.ReservationUpdateSerializer, partial=True),
        )
        return Response(self.reservation_body(reservation.id))


class ReservationActionView(FloorBase):
    required_permissions = {"post": RESERVATIONS}

    @extend_schema(
        request=s.ReservationActionSerializer,
        responses=s.ReservationSerializer,
        operation_id="reservations_action",
    )
    def post(self, request: Request, location_id: str, reservation_id: str) -> Response:
        reservation = selectors.get_reservation(self.location, reservation_id)
        data = self.validated(s.ReservationActionSerializer)
        action = data["action"]
        if action == "confirm":
            services.confirm(reservation=reservation)
        elif action == "arrive":
            services.mark_arrived(reservation=reservation)
        elif action == "cancel":
            services.cancel_reservation(reservation=reservation, reason=data.get("reason", ""))
        else:
            services.mark_no_show(reservation=reservation)
        return Response(self.reservation_body(reservation.id))


class ReservationAvailabilityView(FloorBase):
    required_permissions = {"get": VIEW}

    @extend_schema(
        parameters=[
            OpenApiParameter("starts_at", str, required=True),
            OpenApiParameter("party_size", int, required=True),
            OpenApiParameter("duration_minutes", int, required=False),
        ],
        responses=s.AvailabilitySerializer,
        operation_id="reservations_availability",
    )
    def get(self, request: Request, location_id: str) -> Response:
        from django.utils.dateparse import parse_datetime

        starts_at = parse_datetime(request.query_params.get("starts_at", ""))
        try:
            party_size = int(request.query_params.get("party_size", "0"))
        except ValueError:
            party_size = 0
        if starts_at is None or starts_at.tzinfo is None or party_size < 1:
            raise errors.ValidationError("Give an ISO start time with timezone and a party size.")
        settings = services.settings_for(self.location)
        duration = int(
            request.query_params.get("duration_minutes")
            or services.duration_for(settings, party_size)
        )
        found = selectors.available_tables(self.location, starts_at, duration, party_size)
        return Response(s.AvailabilitySerializer({"tables": found}).data)


class ReservationSettingsView(FloorBase):
    required_permissions = {"get": VIEW, "put": EDIT_PLAN}

    @extend_schema(
        responses=s.ReservationSettingsSerializer, operation_id="reservation_settings_retrieve"
    )
    def get(self, request: Request, location_id: str) -> Response:
        return Response(s.ReservationSettingsSerializer(services.settings_for(self.location)).data)

    @extend_schema(
        request=s.ReservationSettingsSerializer,
        responses=s.ReservationSettingsSerializer,
        operation_id="reservation_settings_update",
    )
    def put(self, request: Request, location_id: str) -> Response:
        settings = services.update_settings(
            location=self.location, data=self.validated(s.ReservationSettingsSerializer)
        )
        return Response(s.ReservationSettingsSerializer(settings).data)


# --- Waitlist (FOH-04) -------------------------------------------------------------------------


class WaitlistView(FloorBase):
    required_permissions = {"get": VIEW, "post": RESERVATIONS}

    @extend_schema(responses=s.WaitlistEntrySerializer(many=True), operation_id="waitlist_list")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(
            s.WaitlistEntrySerializer(selectors.waitlist(self.location), many=True).data
        )

    @extend_schema(
        request=s.WaitlistWriteSerializer,
        responses={201: s.WaitlistEntrySerializer},
        operation_id="waitlist_add",
    )
    def post(self, request: Request, location_id: str) -> Response:
        entry = services.add_to_waitlist(
            location=self.location, actor=self.actor, **self.validated(s.WaitlistWriteSerializer)
        )
        return Response(s.WaitlistEntrySerializer(entry).data, status=status.HTTP_201_CREATED)


class WaitlistActionView(FloorBase):
    required_permissions = {"post": RESERVATIONS}

    @extend_schema(
        request=s.WaitlistActionSerializer,
        responses=s.WaitlistEntrySerializer,
        operation_id="waitlist_action",
    )
    def post(self, request: Request, location_id: str, entry_id: str) -> Response:
        entry = selectors.get_waitlist_entry(self.location, entry_id)
        action = self.validated(s.WaitlistActionSerializer)["action"]
        if action == "notify":
            entry = services.notify_table_ready(entry=entry)
        else:
            status_ = WaitlistStatus.CANCELED if action == "cancel" else WaitlistStatus.LEFT
            entry = services.end_waitlist_entry(entry=entry, status=status_)
        return Response(s.WaitlistEntrySerializer(entry).data)
