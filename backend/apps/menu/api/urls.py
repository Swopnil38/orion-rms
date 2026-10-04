from django.urls import path

from . import views

P = "locations/<uuid:location_id>/menu/"

urlpatterns = [
    path(P + "catalog", views.CatalogView.as_view()),
    path(P + "menus", views.MenuListView.as_view()),
    path(P + "menus/<uuid:menu_id>", views.MenuDetailView.as_view()),
    path(P + "menus/<uuid:menu_id>/availability", views.MenuAvailabilityView.as_view()),
    path(P + "categories", views.CategoryListView.as_view()),
    path(P + "categories/<uuid:category_id>", views.CategoryDetailView.as_view()),
    path(P + "items", views.ItemListView.as_view()),
    path(P + "items/<uuid:item_id>", views.ItemDetailView.as_view()),
    path(P + "items/<uuid:item_id>/price", views.ItemPriceView.as_view()),
    path(P + "items/<uuid:item_id>/eighty-six", views.ItemEightySixView.as_view()),
    path(P + "eighty-six", views.EightySixListView.as_view()),
    path(P + "modifier-groups", views.ModifierGroupListView.as_view()),
    path(P + "modifier-groups/<uuid:group_id>", views.ModifierGroupDetailView.as_view()),
    path(P + "tax-categories", views.TaxCategoryListView.as_view()),
    path(P + "tax-categories/<uuid:tax_category_id>", views.TaxCategoryDetailView.as_view()),
]
