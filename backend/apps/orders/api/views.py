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
from . import serializers as s

VIEW = "orders.view"
CREATE = "orders.create"
SETTINGS = "orders.manage_settings"


class OrdersBase(LocationAPIView):
    def ctx(self) -> dict[str, str]:
        return {"currency": self.location.currency}

    def check_body(self, check_id: Any) -> dict[str, Any]:
        check = selectors.get_check_detail(self.location, check_id)
        return s.CheckSerializer(check, context=self.ctx()).data

    def respond(self, check: Any, code: int = status.HTTP_200_OK) -> Response:
        return Response(self.check_body(check.id), status=code)


class CheckMutationBase(OrdersBase):
    idempotency_required = True


class CheckListView(CheckMutationBase):
    required_permissions = {"get": VIEW, "post": CREATE}

    @extend_schema(
        parameters=[
            OpenApiParameter("status", str, enum=["open", "closed"], required=False),
            OpenApiParameter("day", str, required=False, description="YYYY-MM-DD (closed)"),
            OpenApiParameter("mine", bool, required=False),
        ],
        responses=s.CheckSummarySerializer(many=True),
        operation_id="checks_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        if request.query_params.get("status") == "closed":
            raw = request.query_params.get("day")
            try:
                day = (
                    date.fromisoformat(raw) if raw else business_day(self.location, timezone.now())
                )
            except ValueError:
                raise errors.ValidationError(fields={"day": ["Use YYYY-MM-DD."]}) from None
            qs = selectors.closed_checks(self.location, business_day=day)
        else:
            mine = request.query_params.get("mine") in ("1", "true")
            qs = selectors.open_checks(self.location, server_id=self.actor.pk if mine else None)
        return Response(s.CheckSummarySerializer(qs, many=True, context=self.ctx()).data)

    @extend_schema(
        request=s.CheckOpenSerializer,
        responses={201: s.CheckSerializer},
        operation_id="checks_open",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.CheckOpenSerializer)
        check = services.open_check(
            location=self.location,
            actor=self.actor,
            client_id=data.pop("id", None),
            **data,
        )
        return self.respond(check, status.HTTP_201_CREATED)


class CheckDetailView(CheckMutationBase):
    required_permissions = {"get": VIEW, "patch": CREATE}

    @extend_schema(responses=s.CheckSerializer, operation_id="checks_retrieve")
    def get(self, request: Request, location_id: str, check_id: str) -> Response:
        return Response(self.check_body(check_id))

    @extend_schema(
        request=s.CheckUpdateSerializer, responses=s.CheckSerializer, operation_id="checks_update"
    )
    def patch(self, request: Request, location_id: str, check_id: str) -> Response:
        check = selectors.get_check(self.location, check_id)
        data = self.validated(s.CheckUpdateSerializer, partial=True)
        return self.respond(services.update_check(check=check, data=data))


class CheckItemsView(CheckMutationBase):
    required_permissions = {"post": CREATE}

    @extend_schema(
        request=s.ItemsAddSerializer, responses=s.CheckSerializer, operation_id="checks_add_items"
    )
    def post(self, request: Request, location_id: str, check_id: str) -> Response:
        check = selectors.get_check(self.location, check_id)
        data = self.validated(s.ItemsAddSerializer)
        items = [{**i, "modifiers": _plain(i.get("modifiers", []))} for i in data["items"]]
        check = services.add_items(check=check, items=items, actor=self.actor)
        if data["send"]:
            check = services.send_items(check=check, actor=self.actor)
        return self.respond(check)


def _plain(picks: list[Any]) -> list[dict[str, Any]]:
    return [
        {"option_id": str(p["option_id"]), "children": list(p.get("children") or [])} for p in picks
    ]


class CheckItemDetailView(CheckMutationBase):
    required_permissions = {"patch": CREATE}

    @extend_schema(
        request=s.ItemUpdateSerializer,
        responses=s.CheckSerializer,
        operation_id="checks_items_update",
    )
    def patch(self, request: Request, location_id: str, check_id: str, item_id: str) -> Response:
        item = _item_on(self.location, check_id, item_id)
        data = self.validated(s.ItemUpdateSerializer, partial=True)
        if "modifiers" in data:
            data["modifiers"] = _plain(data["modifiers"])
        return self.respond(services.update_item(item=item, data=data))


def _item_on(location: Any, check_id: str, item_id: str) -> Any:
    item = selectors.get_item(location, item_id)
    if str(item.check_ref_id) != str(check_id):
        raise errors.NotFound()
    return item


class CheckItemVoidView(CheckMutationBase):
    required_permissions = {"post": CREATE}

    @extend_schema(
        request=s.VoidItemSerializer, responses=s.CheckSerializer, operation_id="checks_items_void"
    )
    def post(self, request: Request, location_id: str, check_id: str, item_id: str) -> Response:
        item = _item_on(self.location, check_id, item_id)
        data = self.validated(s.VoidItemSerializer)
        check = services.void_item(
            item=item,
            actor=self.actor,
            reason=data["reason"],
            approval_token=data.get("approval_token") or None,
            was_made=data.get("was_made"),
        )
        return self.respond(check)


class CheckSendView(CheckMutationBase):
    required_permissions = {"post": CREATE}

    @extend_schema(
        request=s.SendSerializer, responses=s.CheckSerializer, operation_id="checks_send"
    )
    def post(self, request: Request, location_id: str, check_id: str) -> Response:
        check = selectors.get_check(self.location, check_id)
        data = self.validated(s.SendSerializer)
        return self.respond(
            services.send_items(check=check, actor=self.actor, item_ids=data.get("item_ids"))
        )


class CheckCourseView(CheckMutationBase):
    required_permissions = {"post": CREATE}

    @extend_schema(
        request=s.CourseActionSerializer, responses=s.CheckSerializer, operation_id="checks_course"
    )
    def post(self, request: Request, location_id: str, check_id: str) -> Response:
        check = selectors.get_check(self.location, check_id)
        data = self.validated(s.CourseActionSerializer)
        if data["action"] == "hold":
            check = services.hold_course(
                check=check, course=data["course"], fire_at=data.get("fire_at")
            )
        else:
            check = services.fire_course(check=check, course=data["course"], actor=self.actor)
        return self.respond(check)


class CheckDiscountsView(CheckMutationBase):
    required_permissions = {"post": CREATE}

    @extend_schema(
        request=s.DiscountApplySerializer,
        responses=s.CheckSerializer,
        operation_id="checks_discounts_apply",
    )
    def post(self, request: Request, location_id: str, check_id: str) -> Response:
        check = selectors.get_check(self.location, check_id)
        data = self.validated(s.DiscountApplySerializer)
        data["approval_token"] = data.get("approval_token") or None
        return self.respond(services.apply_discount(check=check, actor=self.actor, **data))


class CheckDiscountDetailView(CheckMutationBase):
    required_permissions = {"delete": CREATE}

    @extend_schema(responses=s.CheckSerializer, operation_id="checks_discounts_remove")
    def delete(
        self, request: Request, location_id: str, check_id: str, applied_id: str
    ) -> Response:
        check = selectors.get_check(self.location, check_id)
        return self.respond(
            services.remove_discount(check=check, applied_id=applied_id, actor=self.actor)
        )


class CheckTransferView(CheckMutationBase):
    required_permissions = {"post": CREATE}

    @extend_schema(
        request=s.TransferSerializer, responses=s.CheckSerializer, operation_id="checks_transfer"
    )
    def post(self, request: Request, location_id: str, check_id: str) -> Response:
        check = selectors.get_check(self.location, check_id)
        data = self.validated(s.TransferSerializer)
        target = selectors.get_check(self.location, data["target_check_id"])
        services.transfer_items(
            source=check, target=target, item_ids=data["item_ids"], actor=self.actor
        )
        return self.respond(check)


class CheckMergeView(CheckMutationBase):
    required_permissions = {"post": CREATE}

    @extend_schema(
        request=s.MergeSerializer, responses=s.CheckSerializer, operation_id="checks_merge"
    )
    def post(self, request: Request, location_id: str, check_id: str) -> Response:
        check = selectors.get_check(self.location, check_id)
        other = selectors.get_check(
            self.location, self.validated(s.MergeSerializer)["other_check_id"]
        )
        return self.respond(services.merge_checks(into=check, other=other, actor=self.actor))


class CheckServerView(CheckMutationBase):
    required_permissions = {"post": CREATE}

    @extend_schema(
        request=s.ServerSerializer, responses=s.CheckSerializer, operation_id="checks_set_server"
    )
    def post(self, request: Request, location_id: str, check_id: str) -> Response:
        check = selectors.get_check(self.location, check_id)
        server_id = self.validated(s.ServerSerializer)["server_id"]
        return self.respond(
            services.transfer_check(check=check, server_id=server_id, actor=self.actor)
        )


class CheckActionView(CheckMutationBase):
    required_permissions = {"post": CREATE}

    @extend_schema(
        request=s.CheckActionSerializer, responses=s.CheckSerializer, operation_id="checks_action"
    )
    def post(self, request: Request, location_id: str, check_id: str) -> Response:
        check = selectors.get_check(self.location, check_id)
        data = self.validated(s.CheckActionSerializer)
        token = data.get("approval_token") or None
        action = data["action"]
        if action == "print":
            check = services.print_check(check=check)
        elif action == "close":
            check = services.close_check(check=check, actor=self.actor)
        elif action == "reopen":
            check = services.reopen_check(
                check=check, actor=self.actor, reason=data["reason"], approval_token=token
            )
        else:
            check = services.void_check(
                check=check, actor=self.actor, reason=data["reason"], approval_token=token
            )
        return self.respond(check)


# --- Configuration -------------------------------------------------------------------------------


class DiscountListView(OrdersBase):
    required_permissions = {"get": VIEW, "post": SETTINGS}

    @extend_schema(responses=s.DiscountSerializer(many=True), operation_id="discounts_list")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(
            s.DiscountSerializer(selectors.discounts(self.organization), many=True).data
        )

    @extend_schema(
        request=s.DiscountSerializer,
        responses={201: s.DiscountSerializer},
        operation_id="discounts_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        discount = services.save_discount(
            organization=self.organization,
            data=self.validated(s.DiscountSerializer),
            actor=self.actor,
        )
        return Response(s.DiscountSerializer(discount).data, status=status.HTTP_201_CREATED)


class DiscountDetailView(OrdersBase):
    required_permissions = {"put": SETTINGS}

    @extend_schema(
        request=s.DiscountSerializer,
        responses=s.DiscountSerializer,
        operation_id="discounts_update",
    )
    def put(self, request: Request, location_id: str, discount_id: str) -> Response:
        discount = selectors.get_discount(self.organization, discount_id)
        discount = services.save_discount(
            organization=self.organization,
            discount=discount,
            data=self.validated(s.DiscountSerializer),
        )
        return Response(s.DiscountSerializer(discount).data)


class ReasonCodeListView(OrdersBase):
    required_permissions = {"get": VIEW, "post": SETTINGS}

    @extend_schema(
        parameters=[OpenApiParameter("kind", str, required=False)],
        responses=s.ReasonCodeSerializer(many=True),
        operation_id="reason_codes_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        qs = selectors.reason_codes(self.organization, kind=request.query_params.get("kind"))
        return Response(s.ReasonCodeSerializer(qs, many=True).data)

    @extend_schema(
        request=s.ReasonCodeSerializer,
        responses={201: s.ReasonCodeSerializer},
        operation_id="reason_codes_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        reason = services.save_reason_code(
            organization=self.organization,
            data=self.validated(s.ReasonCodeSerializer),
            actor=self.actor,
        )
        return Response(s.ReasonCodeSerializer(reason).data, status=status.HTTP_201_CREATED)


class ReasonCodeDetailView(OrdersBase):
    required_permissions = {"put": SETTINGS}

    @extend_schema(
        request=s.ReasonCodeSerializer,
        responses=s.ReasonCodeSerializer,
        operation_id="reason_codes_update",
    )
    def put(self, request: Request, location_id: str, reason_id: str) -> Response:
        reason = selectors.get_reason_code(self.organization, reason_id)
        reason = services.save_reason_code(
            organization=self.organization,
            reason=reason,
            data=self.validated(s.ReasonCodeSerializer),
        )
        return Response(s.ReasonCodeSerializer(reason).data)


class OrderSettingsView(OrdersBase):
    required_permissions = {"get": VIEW, "put": SETTINGS}

    @extend_schema(responses=s.OrderSettingsSerializer, operation_id="order_settings_retrieve")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(s.OrderSettingsSerializer(selectors.order_settings(self.location)).data)

    @extend_schema(
        request=s.OrderSettingsSerializer,
        responses=s.OrderSettingsSerializer,
        operation_id="order_settings_update",
    )
    def put(self, request: Request, location_id: str) -> Response:
        updated = services.update_settings(
            location=self.location,
            data=self.validated(s.OrderSettingsSerializer, partial=True),
            actor=self.actor,
        )
        return Response(s.OrderSettingsSerializer(updated).data)
