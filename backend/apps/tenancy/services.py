from __future__ import annotations

from dataclasses import dataclass
from datetime import time
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from apps.core import errors
from apps.core.crypto import keyed_digest, new_code, new_token
from apps.core.events import publish

from .events import DeviceRegistered, DeviceRevoked, LocationProfileUpdated
from .models import Brand, Device, DeviceKind, DeviceRegistrationCode, Location, Organization


@dataclass(frozen=True)
class IssuedCode:
    registration: DeviceRegistrationCode
    code: str


@dataclass(frozen=True)
class RegisteredDevice:
    device: Device
    token: str


@transaction.atomic
def create_organization(*, name: str, slug: str | None = None) -> Organization:
    return Organization.objects.create(name=name, slug=slug or slugify(name))


@transaction.atomic
def create_brand(*, organization: Organization, name: str, actor: Any = None) -> Brand:
    return Brand.objects.create(organization=organization, name=name, created_by=actor)


@transaction.atomic
def create_location(
    *,
    brand: Brand,
    name: str,
    slug: str | None = None,
    timezone_name: str | None = None,
    currency: str | None = None,
    business_day_cutoff: time | None = None,
    prices_include_tax: bool = False,
    is_commissary: bool = False,
    actor: Any = None,
) -> Location:
    return Location.objects.create(
        organization_id=brand.organization_id,
        brand=brand,
        name=name,
        slug=slug or slugify(name),
        timezone=timezone_name or settings.ORION_DEFAULT_TIMEZONE,
        currency=currency or settings.ORION_DEFAULT_CURRENCY,
        business_day_cutoff=business_day_cutoff or time(4, 0),
        prices_include_tax=prices_include_tax,
        is_commissary=is_commissary,
        created_by=actor,
    )


@transaction.atomic
def set_location_coordinates(
    *, location: Location, latitude: Decimal | None, longitude: Decimal | None
) -> Location:
    """Where the location is, for local weather (INT-05). Both or neither."""
    if (latitude is None) != (longitude is None):
        raise errors.ValidationError(fields={"latitude": ["Set both latitude and longitude."]})
    if (
        latitude is not None
        and longitude is not None
        and not (-90 <= latitude <= 90 and -180 <= longitude <= 180)
    ):
        raise errors.ValidationError(fields={"latitude": ["Coordinates are out of range."]})
    location.latitude, location.longitude = latitude, longitude
    location.save(update_fields=["latitude", "longitude", "updated_at"])
    return location


_PROFILE_FIELDS = (
    "name",
    "timezone",
    "currency",
    "locale",
    "business_day_cutoff",
    "prices_include_tax",
    "address",
    "phone",
)


@transaction.atomic
def update_location_profile(*, location: Location, actor: Any, changes: dict[str, Any]) -> Location:
    """PLT-01: a GM edits the location's timezone, currency, business-day cutoff and contact.

    Changing the timezone, currency or cutoff moves what "today" means, so it is audited with
    before/after values.
    """
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    unknown = set(changes) - set(_PROFILE_FIELDS)
    if unknown:
        raise errors.ValidationError(fields={k: ["Not editable."] for k in sorted(unknown)})
    if "timezone" in changes:
        try:
            ZoneInfo(changes["timezone"])
        except (ZoneInfoNotFoundError, ValueError):
            raise errors.ValidationError(fields={"timezone": ["Unknown timezone."]}) from None
    if "currency" in changes:
        code = str(changes["currency"]).upper()
        if len(code) != 3 or not code.isalpha():
            raise errors.ValidationError(fields={"currency": ["Use a 3-letter currency code."]})
        changes["currency"] = code
    if "name" in changes and not str(changes["name"]).strip():
        raise errors.ValidationError(fields={"name": ["Name is required."]})
    before = {k: str(getattr(location, k)) for k in changes}
    for field, value in changes.items():
        setattr(location, field, value)
    location.save(update_fields=[*changes, "updated_at"])
    after = {k: str(getattr(location, k)) for k in changes}
    if before != after:
        publish(
            LocationProfileUpdated(
                organization_id=location.organization_id,
                location_id=location.id,
                actor_id=getattr(actor, "id", None),
                before=before,
                after=after,
            )
        )
    return location


@transaction.atomic
def issue_device_code(*, location: Location, kind: str, actor: Any) -> IssuedCode:
    """A GM creates a one-time code that a tablet uses to register itself (PLT-04)."""
    if kind not in DeviceKind.values:
        raise errors.ValidationError(fields={"kind": ["Unknown device kind."]})
    code = new_code()
    registration = DeviceRegistrationCode.objects.create(
        organization_id=location.organization_id,
        location=location,
        kind=kind,
        code_digest=keyed_digest(code, purpose="device-code"),
        expires_at=timezone.now() + settings.ORION_DEVICE_CODE_TTL,
        created_by=actor,
    )
    return IssuedCode(registration=registration, code=code)


@transaction.atomic
def register_device(*, code: str, name: str) -> RegisteredDevice:
    digest = keyed_digest(code.strip().upper(), purpose="device-code")
    registration = (
        DeviceRegistrationCode.objects.select_for_update().filter(code_digest=digest).first()
    )
    if (
        registration is None
        or registration.used_at is not None
        or registration.expires_at <= timezone.now()
    ):
        raise errors.ValidationError(
            "This code is invalid or has expired. Ask a manager for a new one.",
            code="invalid_device_code",
            fields={"code": ["Invalid or expired code."]},
        )
    token = new_token()
    device = Device.objects.create(
        organization_id=registration.organization_id,
        location_id=registration.location_id,
        name=name,
        kind=registration.kind,
        token_digest=keyed_digest(token, purpose="device-token"),
        created_by_id=registration.created_by_id,
    )
    registration.used_at = timezone.now()
    registration.device = device
    registration.save(update_fields=["used_at", "device", "updated_at"])
    publish(
        DeviceRegistered(
            organization_id=device.organization_id,
            location_id=device.location_id,
            device_id=device.id,
            kind=device.kind,
            registered_via_code_by=registration.created_by_id,
        )
    )
    return RegisteredDevice(device=device, token=token)


@transaction.atomic
def revoke_device(*, device: Device, actor: Any) -> Device:
    device = Device.objects.select_for_update().get(pk=device.pk)
    if device.revoked_at is None:
        device.revoked_at = timezone.now()
        device.save(update_fields=["revoked_at", "updated_at"])
        publish(
            DeviceRevoked(
                organization_id=device.organization_id,
                location_id=device.location_id,
                device_id=device.id,
                actor_id=getattr(actor, "pk", None),
            )
        )
    return device


def touch_device(*, device: Device) -> None:
    now = timezone.now()
    if device.last_seen_at is None or (now - device.last_seen_at).total_seconds() > 60:
        Device.objects.filter(pk=device.pk).update(last_seen_at=now)
