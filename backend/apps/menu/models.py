"""Menus, categories, items, modifiers, tax categories and the 86 list (MNU-01..05, POS-06).

The catalog (items, modifier groups, tax categories) is organization-wide so it can be shared
across locations; prices, tax rates, 86 status and menu availability are set per location.
"""

from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.models import TenantModel
from apps.core.money import MoneyField


class Allergen(models.TextChoices):
    """The 14 major allergens (EU FIC list, also covering the US major nine)."""

    CELERY = "celery", "Celery"
    GLUTEN = "gluten", "Cereals containing gluten"
    CRUSTACEANS = "crustaceans", "Crustaceans"
    EGGS = "eggs", "Eggs"
    FISH = "fish", "Fish"
    LUPIN = "lupin", "Lupin"
    MILK = "milk", "Milk"
    MOLLUSCS = "molluscs", "Molluscs"
    MUSTARD = "mustard", "Mustard"
    TREE_NUTS = "tree_nuts", "Tree nuts"
    PEANUTS = "peanuts", "Peanuts"
    SESAME = "sesame", "Sesame"
    SOY = "soy", "Soy"
    SULPHITES = "sulphites", "Sulphites"


class DietaryTag(models.TextChoices):
    VEGAN = "vegan", "Vegan"
    VEGETARIAN = "vegetarian", "Vegetarian"
    GLUTEN_FREE = "gluten_free", "Gluten-free"
    DAIRY_FREE = "dairy_free", "Dairy-free"
    HALAL = "halal", "Halal"
    KOSHER = "kosher", "Kosher"
    NUT_FREE = "nut_free", "Nut-free"


class Course(models.TextChoices):
    STARTER = "starter", "Starter"
    MAIN = "main", "Main"
    DESSERT = "dessert", "Dessert"
    DRINK = "drink", "Drink"


class StationKey(models.TextChoices):
    """Routing keys; kitchen stations subscribe to one or more of these (KDS-01)."""

    GRILL = "grill", "Grill"
    FRY = "fry", "Fry"
    SAUTE = "saute", "Sauté"
    COLD = "cold", "Cold"
    PASTRY = "pastry", "Pastry"
    BAR = "bar", "Bar"
    NONE = "none", "No kitchen ticket"


class TaxCategory(TenantModel):
    name = models.CharField(max_length=80)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "name"], name="taxcategory_unique_name")
        ]


class LocationTaxRate(TenantModel):
    """Tax rate for a category at a location, in basis points (8.875% = 888)."""

    location = models.ForeignKey("tenancy.Location", on_delete=models.CASCADE, related_name="+")
    tax_category = models.ForeignKey(TaxCategory, on_delete=models.CASCADE, related_name="rates")
    rate_bp = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["location", "tax_category"], name="locationtaxrate_unique"
            )
        ]


class Menu(TenantModel):
    name = models.CharField(max_length=120)
    sort_order = models.PositiveIntegerField(default=0)
    archived_at = models.DateTimeField(null=True, blank=True)


class MenuAvailability(TenantModel):
    """A window when a menu is offered at a location. A menu with no windows at a location is
    offered all day there; a menu is only offered at locations it has a MenuLocation row for."""

    menu = models.ForeignKey(Menu, on_delete=models.CASCADE, related_name="availability")
    location = models.ForeignKey("tenancy.Location", on_delete=models.CASCADE, related_name="+")
    weekday = models.PositiveSmallIntegerField()  # 0 = Monday
    start_time = models.TimeField()
    end_time = models.TimeField()  # may be earlier than start (crosses midnight)


class MenuLocation(TenantModel):
    menu = models.ForeignKey(Menu, on_delete=models.CASCADE, related_name="locations")
    location = models.ForeignKey("tenancy.Location", on_delete=models.CASCADE, related_name="+")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["menu", "location"], name="menulocation_unique")
        ]


class Category(TenantModel):
    menu = models.ForeignKey(Menu, on_delete=models.CASCADE, related_name="categories")
    name = models.CharField(max_length=120)
    sort_order = models.PositiveIntegerField(default=0)
    color_index = models.PositiveSmallIntegerField(default=0)  # 12-colour category palette
    archived_at = models.DateTimeField(null=True, blank=True)


class Item(TenantModel):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="items")
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    price = MoneyField()  # base price in minor units; per-location override in ItemLocation
    tax_category = models.ForeignKey(
        TaxCategory, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    image_url = models.URLField(blank=True)
    allergens = ArrayField(
        models.CharField(max_length=16, choices=Allergen.choices), default=list, blank=True
    )
    dietary_tags = ArrayField(
        models.CharField(max_length=16, choices=DietaryTag.choices), default=list, blank=True
    )
    station = models.CharField(max_length=16, choices=StationKey.choices, default=StationKey.NONE)
    course = models.CharField(max_length=16, choices=Course.choices, default=Course.MAIN)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    archived_at = models.DateTimeField(null=True, blank=True)


class ItemLocation(TenantModel):
    """Per-location settings for an item: price override and 86 status (MNU-02, MNU-05)."""

    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="location_settings")
    location = models.ForeignKey("tenancy.Location", on_delete=models.CASCADE, related_name="+")
    price_override = MoneyField(null=True, blank=True)
    is_86d = models.BooleanField(default=False)
    eighty_sixed_at = models.DateTimeField(null=True, blank=True)
    eighty_six_reason = models.CharField(max_length=32, blank=True)  # manual | out_of_stock

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["item", "location"], name="itemlocation_unique")
        ]


class ModifierGroup(TenantModel):
    name = models.CharField(max_length=120)
    min_select = models.PositiveSmallIntegerField(default=0)
    max_select = models.PositiveSmallIntegerField(default=1)  # 0 = unlimited
    archived_at = models.DateTimeField(null=True, blank=True)

    @property
    def is_required(self) -> bool:
        return self.min_select > 0


class ModifierOption(TenantModel):
    group = models.ForeignKey(ModifierGroup, on_delete=models.CASCADE, related_name="options")
    name = models.CharField(max_length=120)
    price_delta = MoneyField(default=0)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    # One level of nesting: choosing this option opens these groups (MNU-03).
    child_groups = models.ManyToManyField(ModifierGroup, blank=True, related_name="parent_options")


class ItemModifierGroup(TenantModel):
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="modifier_links")
    group = models.ForeignKey(ModifierGroup, on_delete=models.CASCADE, related_name="item_links")
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["item", "group"], name="itemmodifiergroup_unique")
        ]
