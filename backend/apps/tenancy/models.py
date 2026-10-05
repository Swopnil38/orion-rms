"""Tenancy hierarchy Organization → Brand → Location, and registered devices (PLT-01, PLT-04)."""

from datetime import time

from django.conf import settings
from django.db import models

from apps.core.models import BaseModel, LocationModel, TenantModel


class Organization(BaseModel):
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=80, unique=True)

    def __str__(self) -> str:
        return self.name


class Brand(TenantModel):
    name = models.CharField(max_length=200)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "name"], name="brand_unique_name")
        ]

    def __str__(self) -> str:
        return self.name


def _default_currency() -> str:
    return str(settings.ORION_DEFAULT_CURRENCY)


def _default_timezone() -> str:
    return str(settings.ORION_DEFAULT_TIMEZONE)


def _default_locale() -> str:
    return str(settings.ORION_DEFAULT_LOCALE)


class Location(TenantModel):
    brand = models.ForeignKey(Brand, on_delete=models.PROTECT, related_name="locations")
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=80)
    timezone = models.CharField(max_length=64, default=_default_timezone)
    currency = models.CharField(max_length=3, default=_default_currency)
    locale = models.CharField(max_length=16, default=_default_locale)
    business_day_cutoff = models.TimeField(default=time(4, 0))
    prices_include_tax = models.BooleanField(default=False)
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=32, blank=True)
    # For local weather in forecasts (INT-05). Optional; falls back to the labor geofence.
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    # A central kitchen that produces for and transfers to the other locations (INV-07).
    is_commissary = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "slug"], name="location_unique_slug")
        ]

    def __str__(self) -> str:
        return self.name


class DeviceKind(models.TextChoices):
    POS = "pos", "POS terminal"
    KDS = "kds", "KDS station"
    HOST = "host", "Host stand"
    DISPLAY = "display", "Customer display"


class Device(LocationModel):
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=8, choices=DeviceKind.choices)
    token_digest = models.CharField(max_length=64, unique=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"{self.name} ({self.kind})"


class DeviceRegistrationCode(LocationModel):
    kind = models.CharField(max_length=8, choices=DeviceKind.choices)
    code_digest = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    device = models.OneToOneField(
        Device, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
