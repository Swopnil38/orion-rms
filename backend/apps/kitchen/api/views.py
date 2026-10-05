from __future__ import annotations

from typing import Any
from uuid import UUID

from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.api.base import LocationAPIView

from .. import selectors, services
from . import serializers as s

VIEW = "kitchen.view"
BUMP = "kitchen.bump"
MANAGE = "kitchen.manage_stations"


class KitchenBase(LocationAPIView):
    def board(self, station: Any, *, include_done: bool = False) -> dict[str, Any]:
        now = timezone.now()
        tickets = selectors.station_board(station, include_done=include_done)
        ready: set[Any] = set()
        if station.is_expo:
            ids = [i.order_item_id for t in tickets for i in t.items.all()]
            ready = selectors.ready_order_items(self.location, ids)
        ctx = {
            "now": now,
            "ready": ready,
            "aging": lambda t: selectors.aging(station, t, now=now),
        }
        body = {"station": station, "server_time": now, "tickets": tickets}
        return s.BoardSerializer(body, context=ctx).data

    def ticket_body(self, ticket: Any) -> dict[str, Any]:
        station = selectors.get_station(self.location, ticket.station_id)
        data = self.board(station, include_done=True)
        return next(t for t in data["tickets"] if t["id"] == str(ticket.id))


class StationListView(KitchenBase):
    required_permissions = {"get": VIEW, "post": MANAGE}

    @extend_schema(responses=s.StationSerializer(many=True), operation_id="kitchen_stations_list")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(s.StationSerializer(selectors.stations(self.location), many=True).data)

    @extend_schema(
        request=s.StationSerializer,
        responses={201: s.StationSerializer},
        operation_id="kitchen_stations_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        station = services.save_station(
            location=self.location, data=self.validated(s.StationSerializer)
        )
        return Response(s.StationSerializer(station).data, status=status.HTTP_201_CREATED)


class StationDetailView(KitchenBase):
    required_permissions = {"put": MANAGE}

    @extend_schema(
        request=s.StationSerializer,
        responses=s.StationSerializer,
        operation_id="kitchen_stations_update",
    )
    def put(self, request: Request, location_id: str, station_id: str) -> Response:
        station = selectors.get_station(self.location, station_id)
        station = services.save_station(
            location=self.location, station=station, data=self.validated(s.StationSerializer)
        )
        return Response(s.StationSerializer(station).data)


class StationBoardView(KitchenBase):
    required_permissions = {"get": VIEW}

    @extend_schema(
        parameters=[OpenApiParameter("include_done", bool, required=False)],
        responses=s.BoardSerializer,
        operation_id="kitchen_board",
    )
    def get(self, request: Request, location_id: str, station_id: str) -> Response:
        station = selectors.get_station(self.location, station_id)
        include_done = request.query_params.get("include_done") in ("1", "true")
        return Response(self.board(station, include_done=include_done))


class StationAllDayView(KitchenBase):
    required_permissions = {"get": VIEW}

    @extend_schema(responses=s.AllDaySerializer(many=True), operation_id="kitchen_all_day")
    def get(self, request: Request, location_id: str, station_id: str) -> Response:
        station = selectors.get_station(self.location, station_id)
        return Response(s.AllDaySerializer(selectors.all_day(station), many=True).data)


class StationRecallView(KitchenBase):
    required_permissions = {"post": BUMP}

    @extend_schema(request=None, responses=s.TicketSerializer, operation_id="kitchen_recall")
    def post(self, request: Request, location_id: str, station_id: str) -> Response:
        station = selectors.get_station(self.location, station_id)
        ticket = services.recall_last(station=station, actor=self.actor)
        return Response(self.ticket_body(ticket))


class TicketActionView(KitchenBase):
    required_permissions = {"post": BUMP}

    @extend_schema(request=None, responses=s.TicketSerializer)
    def post(self, request: Request, location_id: str, ticket_id: str, action: str) -> Response:
        ticket = selectors.get_ticket(self.location, ticket_id)
        if action == "start":
            ticket = services.start_ticket(ticket=ticket)
        else:
            ticket = services.bump_ticket(ticket=ticket, actor=self.actor)
        return Response(self.ticket_body(ticket))


class TicketItemActionView(KitchenBase):
    required_permissions = {"post": BUMP}

    @extend_schema(request=None, responses=s.TicketSerializer)
    def post(self, request: Request, location_id: str, item_id: str, action: str) -> Response:
        item = selectors.get_ticket_item(self.location, item_id)
        if action == "acknowledge-allergy":
            services.acknowledge_allergy(item=item, actor=self.actor)
        else:
            services.bump_item(item=item, actor=self.actor)
        return Response(self.ticket_body(item.ticket))


class CounterOrdersView(KitchenBase):
    required_permissions = {"get": VIEW}

    @extend_schema(responses=s.CounterOrdersSerializer, operation_id="kitchen_counter_orders")
    def get(self, request: Request, location_id: str) -> Response:
        preparing, ready = selectors.counter_orders(self.location)
        body = {"server_time": timezone.now(), "preparing": preparing, "ready": ready}
        return Response(s.CounterOrdersSerializer(body).data)


class CounterOrderCollectView(KitchenBase):
    required_permissions = {"post": BUMP}

    @extend_schema(
        request=None, responses=s.CounterOrdersSerializer, operation_id="kitchen_counter_collect"
    )
    def post(self, request: Request, location_id: str, check_id: str) -> Response:
        services.collect_order(
            location=self.location, check_id=UUID(str(check_id)), actor=self.actor
        )
        preparing, ready = selectors.counter_orders(self.location)
        body = {"server_time": timezone.now(), "preparing": preparing, "ready": ready}
        return Response(s.CounterOrdersSerializer(body).data)
