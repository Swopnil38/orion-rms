from __future__ import annotations

from typing import Any

from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.api.base import LocationAPIView
from apps.core.time import business_day
from apps.menu import selectors as menu_selectors

from .. import pdf, selectors, services
from . import serializers as s

VIEW = "inventory.view"
EDIT = "inventory.edit"
RECEIVE = "inventory.receive"
COUNT = "inventory.count"
APPROVE = "inventory.approve_count"
PURCHASE = "inventory.purchase"
PREP = "inventory.prep"
TRANSFER = "inventory.transfer"


class InventoryBase(LocationAPIView):
    def ctx(self) -> dict[str, str]:
        return {"currency": self.location.currency}

    def ingredient_row(self, row: selectors.StockRow) -> dict[str, Any]:
        i = row.ingredient
        return {
            "id": i.id,
            "name": i.name,
            "category": i.category,
            "base_unit": i.base_unit,
            "allergens": i.allergens,
            "is_prep": i.is_prep,
            "shelf_life_days": i.shelf_life_days,
            "preferred_supplier_id": i.preferred_supplier_id,
            "purchase_units": [
                {
                    "id": u.id,
                    "name": u.name,
                    "base_quantity": u.base_quantity,
                    "supplier_id": u.supplier_id,
                }
                for u in i.purchase_units.all()
            ],
            "stock": row.stock,
            "below_reorder": row.below_reorder,
        }

    def ingredient_detail(self, ingredient_id: Any) -> dict[str, Any]:
        ingredient = selectors.get_ingredient(self.organization, ingredient_id)
        stock = next(
            (r for r in selectors.stock_rows(self.location) if r.ingredient.id == ingredient.id),
            None,
        )
        body = self.ingredient_row(stock or selectors.StockRow(ingredient, None))
        body["movements"] = list(selectors.movements(self.location, ingredient, limit=50))
        body["cost_history"] = list(selectors.cost_history(self.location, ingredient))
        return s.IngredientDetailSerializer(body, context=self.ctx()).data

    def po_body(self, order_id: Any) -> dict[str, Any]:
        return s.POSerializer(
            selectors.purchase_orders(self.location).get(pk=order_id), context=self.ctx()
        ).data

    def count_body(self, count: Any) -> dict[str, Any]:
        count = selectors.get_count(self.location, count.id)
        data = s.CountSerializer(count).data
        data["lines"] = s.VarianceLineSerializer(
            selectors.count_variance(count), many=True, context=self.ctx()
        ).data
        return data

    def recipe_body(self, recipe: Any) -> dict[str, Any]:
        if recipe is None:
            return {"yield_quantity": 1, "lines": [], "plate_cost": 0}
        cost = selectors.plate_cost(self.location, recipe)
        body = {
            "yield_quantity": recipe.yield_quantity,
            "lines": cost.lines,
            "plate_cost": cost.total,
        }
        return s.RecipeSerializer(body, context=self.ctx()).data


# --- Zones and suppliers -------------------------------------------------------------------------


class ZoneListView(InventoryBase):
    required_permissions = {"get": VIEW, "post": EDIT}

    @extend_schema(responses=s.ZoneSerializer(many=True), operation_id="inventory_zones_list")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(s.ZoneSerializer(selectors.zones(self.location), many=True).data)

    @extend_schema(
        request=s.ZoneSerializer,
        responses={201: s.ZoneSerializer},
        operation_id="inventory_zones_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        zone = services.save_zone(location=self.location, **self.validated(s.ZoneSerializer))
        return Response(s.ZoneSerializer(zone).data, status=status.HTTP_201_CREATED)


class ZoneDetailView(InventoryBase):
    required_permissions = {"put": EDIT, "delete": EDIT}

    @extend_schema(
        request=s.ZoneSerializer, responses=s.ZoneSerializer, operation_id="inventory_zones_update"
    )
    def put(self, request: Request, location_id: str, zone_id: str) -> Response:
        zone = selectors.get_zone(self.location, zone_id)
        zone = services.save_zone(
            location=self.location, zone=zone, **self.validated(s.ZoneSerializer)
        )
        return Response(s.ZoneSerializer(zone).data)

    @extend_schema(responses={204: None}, operation_id="inventory_zones_archive")
    def delete(self, request: Request, location_id: str, zone_id: str) -> Response:
        services.archive(obj=selectors.get_zone(self.location, zone_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class SupplierListView(InventoryBase):
    required_permissions = {"get": VIEW, "post": PURCHASE}

    @extend_schema(
        responses=s.SupplierSerializer(many=True), operation_id="inventory_suppliers_list"
    )
    def get(self, request: Request, location_id: str) -> Response:
        return Response(
            s.SupplierSerializer(
                selectors.suppliers(self.organization), many=True, context=self.ctx()
            ).data
        )

    @extend_schema(
        request=s.SupplierWriteSerializer,
        responses={201: s.SupplierSerializer},
        operation_id="inventory_suppliers_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        supplier = services.save_supplier(
            organization=self.organization,
            data=self.validated(s.SupplierWriteSerializer),
            actor=self.actor,
        )
        return Response(
            s.SupplierSerializer(supplier, context=self.ctx()).data, status=status.HTTP_201_CREATED
        )


class SupplierDetailView(InventoryBase):
    required_permissions = {"patch": PURCHASE, "delete": PURCHASE}

    @extend_schema(
        request=s.SupplierWriteSerializer,
        responses=s.SupplierSerializer,
        operation_id="inventory_suppliers_update",
    )
    def patch(self, request: Request, location_id: str, supplier_id: str) -> Response:
        supplier = selectors.get_supplier(self.organization, supplier_id)
        supplier = services.save_supplier(
            organization=self.organization,
            supplier=supplier,
            data=self.validated(s.SupplierWriteSerializer, partial=True),
        )
        return Response(s.SupplierSerializer(supplier, context=self.ctx()).data)

    @extend_schema(responses={204: None}, operation_id="inventory_suppliers_archive")
    def delete(self, request: Request, location_id: str, supplier_id: str) -> Response:
        services.archive(obj=selectors.get_supplier(self.organization, supplier_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Ingredients and stock (INV-01, INV-02) ------------------------------------------------------


class IngredientListView(InventoryBase):
    required_permissions = {"get": VIEW, "post": EDIT}

    @extend_schema(
        responses=s.IngredientSerializer(many=True), operation_id="inventory_ingredients_list"
    )
    def get(self, request: Request, location_id: str) -> Response:
        rows = [self.ingredient_row(r) for r in selectors.stock_rows(self.location)]
        return Response(s.IngredientSerializer(rows, many=True).data)

    @extend_schema(
        request=s.IngredientWriteSerializer,
        responses={201: s.IngredientDetailSerializer},
        operation_id="inventory_ingredients_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        ingredient = services.save_ingredient(
            organization=self.organization,
            data=self.validated(s.IngredientWriteSerializer),
            actor=self.actor,
        )
        return Response(self.ingredient_detail(ingredient.id), status=status.HTTP_201_CREATED)


class IngredientDetailView(InventoryBase):
    required_permissions = {"get": VIEW, "patch": EDIT, "delete": EDIT}

    @extend_schema(
        responses=s.IngredientDetailSerializer, operation_id="inventory_ingredients_retrieve"
    )
    def get(self, request: Request, location_id: str, ingredient_id: str) -> Response:
        return Response(self.ingredient_detail(ingredient_id))

    @extend_schema(
        request=s.IngredientWriteSerializer,
        responses=s.IngredientDetailSerializer,
        operation_id="inventory_ingredients_update",
    )
    def patch(self, request: Request, location_id: str, ingredient_id: str) -> Response:
        ingredient = selectors.get_ingredient(self.organization, ingredient_id)
        services.save_ingredient(
            organization=self.organization,
            ingredient=ingredient,
            data=self.validated(s.IngredientWriteSerializer, partial=True),
        )
        return Response(self.ingredient_detail(ingredient.id))

    @extend_schema(responses={204: None}, operation_id="inventory_ingredients_archive")
    def delete(self, request: Request, location_id: str, ingredient_id: str) -> Response:
        services.archive(obj=selectors.get_ingredient(self.organization, ingredient_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class IngredientStockView(InventoryBase):
    required_permissions = {"put": EDIT}

    @extend_schema(
        request=s.StockSettingsWriteSerializer,
        responses=s.IngredientDetailSerializer,
        operation_id="inventory_ingredients_set_stock",
    )
    def put(self, request: Request, location_id: str, ingredient_id: str) -> Response:
        ingredient = selectors.get_ingredient(self.organization, ingredient_id)
        services.set_stock_settings(
            ingredient=ingredient,
            location=self.location,
            data=self.validated(s.StockSettingsWriteSerializer),
        )
        return Response(self.ingredient_detail(ingredient.id))


# --- Recipes and plate cost (MNU-04) -------------------------------------------------------------


class ItemRecipeView(InventoryBase):
    required_permissions = {"get": VIEW, "put": EDIT}

    @extend_schema(responses=s.RecipeSerializer, operation_id="inventory_item_recipe_retrieve")
    def get(self, request: Request, location_id: str, item_id: str) -> Response:
        item = menu_selectors.get_item(self.organization, item_id)
        return Response(self.recipe_body(selectors.recipe_for_item(item)))

    @extend_schema(
        request=s.RecipeWriteSerializer,
        responses=s.RecipeSerializer,
        operation_id="inventory_item_recipe_save",
    )
    def put(self, request: Request, location_id: str, item_id: str) -> Response:
        item = menu_selectors.get_item(self.organization, item_id)
        data = self.validated(s.RecipeWriteSerializer)
        recipe = services.save_recipe(
            organization=self.organization, item_id=item.id, actor=self.actor, **data
        )
        return Response(self.recipe_body(selectors.recipe_for_item(recipe.item)))


class PrepRecipeView(InventoryBase):
    required_permissions = {"get": VIEW, "put": EDIT}

    @extend_schema(responses=s.RecipeSerializer, operation_id="inventory_prep_recipe_retrieve")
    def get(self, request: Request, location_id: str, ingredient_id: str) -> Response:
        ingredient = selectors.get_ingredient(self.organization, ingredient_id)
        return Response(self.recipe_body(selectors.recipe_for_prep(ingredient)))

    @extend_schema(
        request=s.RecipeWriteSerializer,
        responses=s.RecipeSerializer,
        operation_id="inventory_prep_recipe_save",
    )
    def put(self, request: Request, location_id: str, ingredient_id: str) -> Response:
        ingredient = selectors.get_ingredient(self.organization, ingredient_id)
        data = self.validated(s.RecipeWriteSerializer)
        services.save_recipe(
            organization=self.organization,
            prep_ingredient_id=ingredient.id,
            actor=self.actor,
            **data,
        )
        return Response(self.recipe_body(selectors.recipe_for_prep(ingredient)))


class ModifierAdjustmentView(InventoryBase):
    required_permissions = {"get": VIEW, "put": EDIT}

    @extend_schema(
        responses=s.AdjustmentListSerializer, operation_id="inventory_modifier_adjustments_retrieve"
    )
    def get(self, request: Request, location_id: str, option_id: str) -> Response:
        option = menu_selectors.get_modifier_option(self.organization, option_id)
        rows = selectors.modifier_adjustments(option)
        return Response(s.AdjustmentListSerializer({"adjustments": rows}).data)

    @extend_schema(
        request=s.AdjustmentListSerializer,
        responses=s.AdjustmentListSerializer,
        operation_id="inventory_modifier_adjustments_save",
    )
    def put(self, request: Request, location_id: str, option_id: str) -> Response:
        option = menu_selectors.get_modifier_option(self.organization, option_id)
        data = self.validated(s.AdjustmentListSerializer)
        services.set_modifier_adjustments(
            organization=self.organization, option_id=option.id, adjustments=data["adjustments"]
        )
        return Response(
            s.AdjustmentListSerializer({"adjustments": selectors.modifier_adjustments(option)}).data
        )


class PlateCostListView(InventoryBase):
    """Theoretical plate cost of every item with a recipe, for the menu screen (MNU-04)."""

    required_permissions = {"get": EDIT}

    @extend_schema(responses=s.PlateCostSerializer(many=True), operation_id="inventory_plate_costs")
    def get(self, request: Request, location_id: str) -> Response:
        rows = [
            {"item_id": k, "plate_cost": v}
            for k, v in selectors.plate_costs_for_items(self.location).items()
        ]
        return Response(s.PlateCostSerializer(rows, many=True, context=self.ctx()).data)


# --- Purchasing (INV-04) -------------------------------------------------------------------------


class PurchaseOrderListView(InventoryBase):
    required_permissions = {"get": VIEW, "post": PURCHASE}

    @extend_schema(
        parameters=[OpenApiParameter("status", str, required=False)],
        responses=s.POSerializer(many=True),
        operation_id="inventory_purchase_orders_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        orders = selectors.purchase_orders(self.location, status=request.query_params.get("status"))
        return Response(s.POSerializer(orders, many=True, context=self.ctx()).data)

    @extend_schema(
        request=s.POWriteSerializer,
        responses={201: s.POSerializer},
        operation_id="inventory_purchase_orders_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        order = services.create_purchase_order(
            location=self.location, actor=self.actor, **self.validated(s.POWriteSerializer)
        )
        return Response(self.po_body(order.id), status=status.HTTP_201_CREATED)


class PurchaseOrderDetailView(InventoryBase):
    required_permissions = {"get": VIEW, "patch": PURCHASE}

    @extend_schema(responses=s.POSerializer, operation_id="inventory_purchase_orders_retrieve")
    def get(self, request: Request, location_id: str, order_id: str) -> Response:
        return Response(self.po_body(selectors.get_purchase_order(self.location, order_id).id))

    @extend_schema(
        request=s.POUpdateSerializer,
        responses=s.POSerializer,
        operation_id="inventory_purchase_orders_update",
    )
    def patch(self, request: Request, location_id: str, order_id: str) -> Response:
        order = selectors.get_purchase_order(self.location, order_id)
        services.update_purchase_order(
            order=order, data=self.validated(s.POUpdateSerializer, partial=True)
        )
        return Response(self.po_body(order.id))


class PurchaseOrderPdfView(InventoryBase):
    """The PO as the PDF the supplier is emailed, for download or printing (INV-04)."""

    required_permissions = {"get": VIEW}

    @extend_schema(
        responses={(200, "application/pdf"): OpenApiTypes.BINARY},
        operation_id="inventory_purchase_orders_pdf",
    )
    def get(self, request: Request, location_id: str, order_id: str) -> HttpResponse:
        order = selectors.get_purchase_order(self.location, order_id)
        document = pdf.purchase_order_pdf(selectors.purchase_order_detail(order))
        response = HttpResponse(document, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="PO-{order.number}.pdf"'
        response["Cache-Control"] = "no-store"
        return response


class PurchaseOrderSendView(InventoryBase):
    required_permissions = {"post": PURCHASE}

    @extend_schema(
        request=None, responses=s.POSerializer, operation_id="inventory_purchase_orders_send"
    )
    def post(self, request: Request, location_id: str, order_id: str) -> Response:
        order = selectors.get_purchase_order(self.location, order_id)
        services.send_purchase_order(order=order, actor=self.actor)
        return Response(self.po_body(order.id))


class PurchaseOrderCancelView(InventoryBase):
    required_permissions = {"post": PURCHASE}

    @extend_schema(
        request=None, responses=s.POSerializer, operation_id="inventory_purchase_orders_cancel"
    )
    def post(self, request: Request, location_id: str, order_id: str) -> Response:
        order = selectors.get_purchase_order(self.location, order_id)
        services.cancel_purchase_order(order=order)
        return Response(self.po_body(order.id))


class ReceiptView(InventoryBase):
    """J-07: receive a delivery against a PO or ad hoc. Requires an Idempotency-Key."""

    required_permissions = {"post": RECEIVE}
    idempotency_required = True

    @extend_schema(
        request=s.ReceiptWriteSerializer,
        responses={201: s.ReceiptSerializer},
        operation_id="inventory_receive",
    )
    def post(self, request: Request, location_id: str) -> Response:
        receipt = services.receive(
            location=self.location, actor=self.actor, **self.validated(s.ReceiptWriteSerializer)
        )
        return Response(s.ReceiptSerializer(receipt).data, status=status.HTTP_201_CREATED)


# --- Counts (INV-05) -----------------------------------------------------------------------------


class CountListView(InventoryBase):
    required_permissions = {"get": COUNT, "post": COUNT}

    @extend_schema(responses=s.CountSerializer(many=True), operation_id="inventory_counts_list")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(s.CountSerializer(selectors.counts(self.location)[:50], many=True).data)

    @extend_schema(
        request=s.CountStartSerializer,
        responses={201: s.CountDetailSerializer},
        operation_id="inventory_counts_start",
    )
    def post(self, request: Request, location_id: str) -> Response:
        count = services.start_count(
            location=self.location, actor=self.actor, **self.validated(s.CountStartSerializer)
        )
        return Response(self.count_body(count), status=status.HTTP_201_CREATED)


class CountDetailView(InventoryBase):
    required_permissions = {"get": COUNT, "put": COUNT}

    @extend_schema(responses=s.CountDetailSerializer, operation_id="inventory_counts_retrieve")
    def get(self, request: Request, location_id: str, count_id: str) -> Response:
        return Response(self.count_body(selectors.get_count(self.location, count_id)))

    @extend_schema(
        request=s.CountLinesWriteSerializer,
        responses=s.CountDetailSerializer,
        operation_id="inventory_counts_record",
    )
    def put(self, request: Request, location_id: str, count_id: str) -> Response:
        count = selectors.get_count(self.location, count_id)
        services.record_counts(
            count=count, lines=self.validated(s.CountLinesWriteSerializer)["lines"]
        )
        return Response(self.count_body(count))


class CountActionView(InventoryBase):
    action: str = ""

    @extend_schema(request=None, responses=s.CountDetailSerializer)
    def post(self, request: Request, location_id: str, count_id: str) -> Response:
        count = selectors.get_count(self.location, count_id)
        if self.action == "submit":
            services.submit_count(count=count)
        elif self.action == "approve":
            services.approve_count(count=count, actor=self.actor)
        else:
            services.discard_count(count=count)
        return Response(self.count_body(count))


class CountSubmitView(CountActionView):
    required_permissions = {"post": COUNT}
    action = "submit"


class CountApproveView(CountActionView):
    required_permissions = {"post": APPROVE}
    action = "approve"


class CountDiscardView(CountActionView):
    required_permissions = {"post": APPROVE}
    action = "discard"


# --- Waste and prep (KDS-06, INV-06) -------------------------------------------------------------


class WasteView(InventoryBase):
    required_permissions = {"get": VIEW, "post": PREP}
    idempotency_required = True

    @extend_schema(responses=s.WasteSerializer(many=True), operation_id="inventory_waste_list")
    def get(self, request: Request, location_id: str) -> Response:
        rows = selectors.waste_entries(self.location)[:100]
        return Response(s.WasteSerializer(rows, many=True, context=self.ctx()).data)

    @extend_schema(
        request=s.WasteWriteSerializer,
        responses={201: s.WasteSerializer},
        operation_id="inventory_waste_log",
    )
    def post(self, request: Request, location_id: str) -> Response:
        entry = services.log_waste(
            location=self.location, actor=self.actor, **self.validated(s.WasteWriteSerializer)
        )
        return Response(
            s.WasteSerializer(entry, context=self.ctx()).data, status=status.HTTP_201_CREATED
        )


class PrepTaskListView(InventoryBase):
    required_permissions = {"get": PREP, "post": PREP}

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "day", str, required=False, description="Business day, YYYY-MM-DD; default today"
            )
        ],
        responses=s.PrepTaskSerializer(many=True),
        operation_id="inventory_prep_tasks_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        day = (
            request.query_params.get("day")
            or business_day(self.location, timezone.now()).isoformat()
        )
        try:
            from datetime import date

            parsed = date.fromisoformat(day)
        except ValueError:
            from apps.core import errors

            raise errors.ValidationError(fields={"day": ["Use YYYY-MM-DD."]}) from None
        return Response(
            s.PrepTaskSerializer(selectors.prep_tasks(self.location, parsed), many=True).data
        )

    @extend_schema(
        request=s.PrepTaskWriteSerializer,
        responses={201: s.PrepTaskSerializer},
        operation_id="inventory_prep_tasks_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        task = services.add_prep_task(
            location=self.location, actor=self.actor, **self.validated(s.PrepTaskWriteSerializer)
        )
        return Response(s.PrepTaskSerializer(task).data, status=status.HTTP_201_CREATED)


class PrepTaskDetailView(InventoryBase):
    required_permissions = {"patch": PREP}

    @extend_schema(
        request=s.PrepTaskDoneSerializer,
        responses=s.PrepTaskSerializer,
        operation_id="inventory_prep_tasks_set_done",
    )
    def patch(self, request: Request, location_id: str, task_id: str) -> Response:
        task = selectors.get_prep_task(self.location, task_id)
        task = services.set_prep_task_done(
            task=task, done=self.validated(s.PrepTaskDoneSerializer)["done"], actor=self.actor
        )
        return Response(s.PrepTaskSerializer(task).data)


class PrepBatchView(InventoryBase):
    required_permissions = {"post": PREP}
    idempotency_required = True

    @extend_schema(
        request=s.PrepBatchWriteSerializer,
        responses={201: s.PrepBatchSerializer},
        operation_id="inventory_prep_batches_produce",
    )
    def post(self, request: Request, location_id: str) -> Response:
        batch = services.produce_batch(
            location=self.location, actor=self.actor, **self.validated(s.PrepBatchWriteSerializer)
        )
        return Response(s.PrepBatchSerializer(batch).data, status=status.HTTP_201_CREATED)


# --- Transfers (INV-07) --------------------------------------------------------------------------

STATUS_PARAM = OpenApiParameter("status", str, required=False)


class TransferBase(InventoryBase):
    def transfer_body(self, transfer_id: Any) -> dict[str, Any]:
        transfer = selectors.get_transfer(self.location, transfer_id)
        return s.TransferSerializer(transfer, context=self.ctx()).data


class TransferDestinationsView(InventoryBase):
    """Other locations of this organization a transfer can go to (commissaries flagged)."""

    required_permissions = {"get": TRANSFER}

    @extend_schema(
        responses=s.TransferLocationSerializer(many=True),
        operation_id="inventory_transfer_destinations",
    )
    def get(self, request: Request, location_id: str) -> Response:
        rows = selectors.transfer_destinations(self.location)
        return Response(s.TransferLocationSerializer(rows, many=True).data)


class TransferListView(TransferBase):
    """Create a draft transfer from this location (the sender)."""

    required_permissions = {"post": TRANSFER}
    idempotency_required = True

    @extend_schema(
        request=s.TransferWriteSerializer,
        responses={201: s.TransferSerializer},
        operation_id="inventory_transfers_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.TransferWriteSerializer)
        transfer = services.create_transfer(
            from_location=self.location,
            to_location_id=data["to_location_id"],
            lines=data["lines"],
            notes=data.get("notes", ""),
            actor=self.actor,
        )
        return Response(self.transfer_body(transfer.id), status=status.HTTP_201_CREATED)


class TransferOutgoingView(TransferBase):
    required_permissions = {"get": VIEW}

    @extend_schema(
        parameters=[STATUS_PARAM],
        responses=s.TransferSerializer(many=True),
        operation_id="inventory_transfers_outgoing",
    )
    def get(self, request: Request, location_id: str) -> Response:
        rows = selectors.outgoing_transfers(
            self.location, status=request.query_params.get("status")
        )[:100]
        return Response(s.TransferSerializer(rows, many=True, context=self.ctx()).data)


class TransferIncomingView(TransferBase):
    required_permissions = {"get": VIEW}

    @extend_schema(
        parameters=[STATUS_PARAM],
        responses=s.TransferSerializer(many=True),
        operation_id="inventory_transfers_incoming",
    )
    def get(self, request: Request, location_id: str) -> Response:
        rows = selectors.incoming_transfers(
            self.location, status=request.query_params.get("status")
        )[:100]
        return Response(s.TransferSerializer(rows, many=True, context=self.ctx()).data)


class TransferDetailView(TransferBase):
    required_permissions = {"get": VIEW, "patch": TRANSFER}

    @extend_schema(responses=s.TransferSerializer, operation_id="inventory_transfers_retrieve")
    def get(self, request: Request, location_id: str, transfer_id: str) -> Response:
        return Response(self.transfer_body(transfer_id))

    @extend_schema(
        request=s.TransferUpdateSerializer,
        responses=s.TransferSerializer,
        operation_id="inventory_transfers_update",
    )
    def patch(self, request: Request, location_id: str, transfer_id: str) -> Response:
        transfer = selectors.get_transfer(self.location, transfer_id, side="from")
        services.update_transfer(
            transfer=transfer, data=self.validated(s.TransferUpdateSerializer, partial=True)
        )
        return Response(self.transfer_body(transfer.id))


class TransferSendView(TransferBase):
    """The sending location dispatches the transfer (stock leaves it now)."""

    required_permissions = {"post": TRANSFER}
    idempotency_required = True

    @extend_schema(
        request=None, responses=s.TransferSerializer, operation_id="inventory_transfers_send"
    )
    def post(self, request: Request, location_id: str, transfer_id: str) -> Response:
        transfer = selectors.get_transfer(self.location, transfer_id, side="from")
        services.send_transfer(transfer=transfer, actor=self.actor)
        return Response(self.transfer_body(transfer.id))


class TransferReceiveView(TransferBase):
    """The receiving location checks in what arrived; differences are kept as variance."""

    required_permissions = {"post": TRANSFER}
    idempotency_required = True

    @extend_schema(
        request=s.TransferReceiveSerializer,
        responses=s.TransferSerializer,
        operation_id="inventory_transfers_receive",
    )
    def post(self, request: Request, location_id: str, transfer_id: str) -> Response:
        transfer = selectors.get_transfer(self.location, transfer_id, side="to")
        data = self.validated(s.TransferReceiveSerializer)
        services.receive_transfer(
            transfer=transfer,
            lines=data["lines"],
            notes=data.get("notes", ""),
            actor=self.actor,
        )
        return Response(self.transfer_body(transfer.id))


class TransferCancelView(TransferBase):
    required_permissions = {"post": TRANSFER}
    idempotency_required = True

    @extend_schema(
        request=None, responses=s.TransferSerializer, operation_id="inventory_transfers_cancel"
    )
    def post(self, request: Request, location_id: str, transfer_id: str) -> Response:
        transfer = selectors.get_transfer(self.location, transfer_id, side="from")
        services.cancel_transfer(transfer=transfer, actor=self.actor)
        return Response(self.transfer_body(transfer.id))
