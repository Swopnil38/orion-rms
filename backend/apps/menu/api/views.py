from __future__ import annotations

from dataclasses import asdict

from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.api.base import LocationAPIView

from .. import selectors, services
from . import serializers as s

MENU_VIEW = "menu.view"
MENU_EDIT = "menu.edit"
MENU_EIGHTY_SIX = "menu.eighty_six"


class MenuBase(LocationAPIView):
    def ctx(self) -> dict[str, str]:
        return {"currency": self.location.currency}

    def item_body(self, item_id: object) -> dict[str, object]:
        item = selectors.get_item(self.organization, str(item_id))
        return s.ItemSerializer(
            selectors.item_rows(self.location, [item])[0], context=self.ctx()
        ).data

    def menu_body(self, menu_id: object) -> dict[str, object]:
        row = next(r for r in selectors.menu_rows(self.location) if r["id"] == menu_id)
        return s.MenuSerializer(row).data

    def group_body(self, group_id: object) -> dict[str, object]:
        row = next(
            r for r in selectors.modifier_group_rows(self.organization) if r["id"] == group_id
        )
        return s.ModifierGroupSerializer(row, context=self.ctx()).data


class MenuListView(MenuBase):
    required_permissions = {"get": MENU_VIEW, "post": MENU_EDIT}

    @extend_schema(responses=s.MenuSerializer(many=True), operation_id="menu_menus_list")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(s.MenuSerializer(selectors.menu_rows(self.location), many=True).data)

    @extend_schema(
        request=s.MenuWriteSerializer,
        responses={201: s.MenuSerializer},
        operation_id="menu_menus_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.MenuWriteSerializer)
        menu = services.create_menu(organization=self.organization, actor=self.actor, **data)
        services.set_menu_availability(
            menu=menu, location=self.location, offered=True, windows=[], actor=self.actor
        )
        return Response(self.menu_body(menu.id), status=status.HTTP_201_CREATED)


class MenuDetailView(MenuBase):
    required_permissions = {"patch": MENU_EDIT, "delete": MENU_EDIT}

    @extend_schema(
        request=s.MenuWriteSerializer, responses=s.MenuSerializer, operation_id="menu_menus_update"
    )
    def patch(self, request: Request, location_id: str, menu_id: str) -> Response:
        menu = selectors.get_menu(self.organization, menu_id)
        services.update_menu(menu=menu, data=self.validated(s.MenuWriteSerializer, partial=True))
        return Response(self.menu_body(menu.id))

    @extend_schema(responses={204: None}, operation_id="menu_menus_archive")
    def delete(self, request: Request, location_id: str, menu_id: str) -> Response:
        services.archive(obj=selectors.get_menu(self.organization, menu_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class MenuAvailabilityView(MenuBase):
    required_permissions = {"put": MENU_EDIT}

    @extend_schema(
        request=s.MenuAvailabilityWriteSerializer,
        responses=s.MenuSerializer,
        operation_id="menu_menus_set_availability",
    )
    def put(self, request: Request, location_id: str, menu_id: str) -> Response:
        menu = selectors.get_menu(self.organization, menu_id)
        data = self.validated(s.MenuAvailabilityWriteSerializer)
        services.set_menu_availability(
            menu=menu,
            location=self.location,
            offered=data["offered"],
            windows=data["windows"],
            actor=self.actor,
        )
        return Response(self.menu_body(menu.id))


class CategoryListView(MenuBase):
    required_permissions = {"get": MENU_VIEW, "post": MENU_EDIT}

    @extend_schema(responses=s.CategorySerializer(many=True), operation_id="menu_categories_list")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(
            s.CategorySerializer(selectors.categories(self.organization), many=True).data
        )

    @extend_schema(
        request=s.CategoryWriteSerializer,
        responses={201: s.CategorySerializer},
        operation_id="menu_categories_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        category = services.create_category(
            organization=self.organization,
            actor=self.actor,
            **self.validated(s.CategoryWriteSerializer),
        )
        return Response(s.CategorySerializer(category).data, status=status.HTTP_201_CREATED)


class CategoryDetailView(MenuBase):
    required_permissions = {"patch": MENU_EDIT, "delete": MENU_EDIT}

    @extend_schema(
        request=s.CategoryWriteSerializer,
        responses=s.CategorySerializer,
        operation_id="menu_categories_update",
    )
    def patch(self, request: Request, location_id: str, category_id: str) -> Response:
        category = selectors.get_category(self.organization, category_id)
        category = services.update_category(
            category=category, data=self.validated(s.CategoryWriteSerializer, partial=True)
        )
        return Response(s.CategorySerializer(category).data)

    @extend_schema(responses={204: None}, operation_id="menu_categories_archive")
    def delete(self, request: Request, location_id: str, category_id: str) -> Response:
        services.archive(obj=selectors.get_category(self.organization, category_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class ItemListView(MenuBase):
    required_permissions = {"get": MENU_VIEW, "post": MENU_EDIT}

    @extend_schema(
        parameters=[OpenApiParameter("category_id", str, required=False)],
        responses=s.ItemSerializer(many=True),
        operation_id="menu_items_list",
    )
    def get(self, request: Request, location_id: str) -> Response:
        category_id = request.query_params.get("category_id")
        if category_id:
            selectors.get_category(self.organization, category_id)
        item_list = list(selectors.items(self.organization, category_id=category_id))
        rows = selectors.item_rows(self.location, item_list)
        return Response(s.ItemSerializer(rows, many=True, context=self.ctx()).data)

    @extend_schema(
        request=s.ItemWriteSerializer,
        responses={201: s.ItemSerializer},
        operation_id="menu_items_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        item = services.create_item(
            organization=self.organization,
            data=self.validated(s.ItemWriteSerializer),
            actor=self.actor,
        )
        return Response(self.item_body(item.id), status=status.HTTP_201_CREATED)


class ItemDetailView(MenuBase):
    required_permissions = {"get": MENU_VIEW, "patch": MENU_EDIT, "delete": MENU_EDIT}

    @extend_schema(responses=s.ItemSerializer, operation_id="menu_items_retrieve")
    def get(self, request: Request, location_id: str, item_id: str) -> Response:
        return Response(self.item_body(item_id))

    @extend_schema(
        request=s.ItemWriteSerializer, responses=s.ItemSerializer, operation_id="menu_items_update"
    )
    def patch(self, request: Request, location_id: str, item_id: str) -> Response:
        item = selectors.get_item(self.organization, item_id)
        services.update_item(
            item=item, data=self.validated(s.ItemWriteSerializer, partial=True), actor=self.actor
        )
        return Response(self.item_body(item.id))

    @extend_schema(responses={204: None}, operation_id="menu_items_archive")
    def delete(self, request: Request, location_id: str, item_id: str) -> Response:
        services.archive(obj=selectors.get_item(self.organization, item_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class ItemPriceView(MenuBase):
    required_permissions = {"put": MENU_EDIT}

    @extend_schema(
        request=s.ItemPriceWriteSerializer,
        responses=s.ItemSerializer,
        operation_id="menu_items_set_price",
    )
    def put(self, request: Request, location_id: str, item_id: str) -> Response:
        item = selectors.get_item(self.organization, item_id)
        data = self.validated(s.ItemPriceWriteSerializer)
        services.set_location_price(
            item=item, location=self.location, price=data["price_override"], actor=self.actor
        )
        return Response(self.item_body(item.id))


class ItemEightySixView(MenuBase):
    required_permissions = {"put": MENU_EIGHTY_SIX}

    @extend_schema(
        request=s.EightySixWriteSerializer,
        responses=s.ItemSerializer,
        operation_id="menu_items_set_86",
    )
    def put(self, request: Request, location_id: str, item_id: str) -> Response:
        item = selectors.get_item(self.organization, item_id)
        data = self.validated(s.EightySixWriteSerializer)
        services.set_86(item=item, location=self.location, is_86d=data["is_86d"], actor=self.actor)
        return Response(self.item_body(item.id))


class EightySixListView(MenuBase):
    required_permissions = {"get": MENU_VIEW}

    @extend_schema(responses=s.EightySixEntrySerializer(many=True), operation_id="menu_86_list")
    def get(self, request: Request, location_id: str) -> Response:
        return Response(
            s.EightySixEntrySerializer(selectors.eighty_six_list(self.location), many=True).data
        )


class ModifierGroupListView(MenuBase):
    required_permissions = {"get": MENU_VIEW, "post": MENU_EDIT}

    @extend_schema(
        responses=s.ModifierGroupSerializer(many=True), operation_id="menu_modifier_groups_list"
    )
    def get(self, request: Request, location_id: str) -> Response:
        rows = selectors.modifier_group_rows(self.organization)
        return Response(s.ModifierGroupSerializer(rows, many=True, context=self.ctx()).data)

    @extend_schema(
        request=s.ModifierGroupWriteSerializer,
        responses={201: s.ModifierGroupSerializer},
        operation_id="menu_modifier_groups_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        group = services.save_modifier_group(
            organization=self.organization,
            data=self.validated(s.ModifierGroupWriteSerializer),
            actor=self.actor,
        )
        return Response(self.group_body(group.id), status=status.HTTP_201_CREATED)


class ModifierGroupDetailView(MenuBase):
    required_permissions = {"put": MENU_EDIT, "delete": MENU_EDIT}

    @extend_schema(
        request=s.ModifierGroupWriteSerializer,
        responses=s.ModifierGroupSerializer,
        operation_id="menu_modifier_groups_update",
    )
    def put(self, request: Request, location_id: str, group_id: str) -> Response:
        group = selectors.get_modifier_group(self.organization, group_id)
        services.save_modifier_group(
            organization=self.organization,
            group=group,
            data=self.validated(s.ModifierGroupWriteSerializer),
            actor=self.actor,
        )
        return Response(self.group_body(group.id))

    @extend_schema(responses={204: None}, operation_id="menu_modifier_groups_archive")
    def delete(self, request: Request, location_id: str, group_id: str) -> Response:
        services.archive(obj=selectors.get_modifier_group(self.organization, group_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class TaxCategoryListView(MenuBase):
    required_permissions = {"get": MENU_VIEW, "post": MENU_EDIT}

    @extend_schema(
        responses=s.TaxCategorySerializer(many=True), operation_id="menu_tax_categories_list"
    )
    def get(self, request: Request, location_id: str) -> Response:
        return Response(
            s.TaxCategorySerializer(selectors.tax_category_rows(self.location), many=True).data
        )

    @extend_schema(
        request=s.TaxCategoryWriteSerializer,
        responses={201: s.TaxCategorySerializer},
        operation_id="menu_tax_categories_create",
    )
    def post(self, request: Request, location_id: str) -> Response:
        data = self.validated(s.TaxCategoryWriteSerializer)
        tc = services.save_tax_category(
            organization=self.organization, location=self.location, actor=self.actor, **data
        )
        return Response(
            {"id": tc.id, "name": tc.name, "rate_bp": data["rate_bp"]},
            status=status.HTTP_201_CREATED,
        )


class TaxCategoryDetailView(MenuBase):
    required_permissions = {"put": MENU_EDIT}

    @extend_schema(
        request=s.TaxCategoryWriteSerializer,
        responses=s.TaxCategorySerializer,
        operation_id="menu_tax_categories_update",
    )
    def put(self, request: Request, location_id: str, tax_category_id: str) -> Response:
        tc = selectors.get_tax_category(self.organization, tax_category_id)
        data = self.validated(s.TaxCategoryWriteSerializer)
        services.save_tax_category(
            organization=self.organization,
            location=self.location,
            tax_category=tc,
            actor=self.actor,
            **data,
        )
        return Response(
            s.TaxCategorySerializer(
                {"id": tc.id, "name": data["name"], "rate_bp": data["rate_bp"]}
            ).data
        )


class CatalogView(MenuBase):
    """Everything the POS needs to take orders at this location, in one read (POS-01)."""

    required_permissions = {"get": MENU_VIEW}

    @extend_schema(responses=s.CatalogSerializer, operation_id="menu_catalog")
    def get(self, request: Request, location_id: str) -> Response:
        catalog = selectors.catalog_for_location(self.location, at=timezone.now())
        return Response(s.CatalogSerializer(asdict(catalog), context=self.ctx()).data)
