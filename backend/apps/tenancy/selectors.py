from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
from uuid import UUID

from django.db.models import QuerySet

from apps.core.crypto import keyed_digest

from .models import Device, DeviceKind, Location, Organization


def get_location(location_id: UUID | str) -> Location | None:
    return Location.objects.select_related("organization", "brand").filter(pk=location_id).first()


def locations_for_scopes(
    *, org_ids: Iterable[UUID], location_ids: Iterable[UUID]
) -> QuerySet[Location]:
    """Locations reachable from org-wide grants (all locations of those orgs) or direct grants."""
    from django.db.models import Q

    return (
        Location.objects.select_related("organization", "brand")
        .filter(Q(organization_id__in=list(org_ids)) | Q(pk__in=list(location_ids)))
        .order_by("organization__name", "name")
    )


def get_organization(org_id: UUID | str) -> Organization | None:
    return Organization.objects.filter(pk=org_id).first()


def active_device_by_token(token: str) -> Device | None:
    if not token:
        return None
    digest = keyed_digest(token, purpose="device-token")
    return (
        Device.objects.select_related("location", "organization")
        .filter(token_digest=digest, revoked_at__isnull=True)
        .first()
    )


def devices_for_location(location: Location) -> QuerySet[Device]:
    return Device.objects.for_location(location).order_by("-created_at")


def kds_online(location: Location, *, now: datetime, within_seconds: int = 180) -> bool:
    """True when a kitchen screen at this location has been seen recently."""
    return (
        Device.objects.for_location(location)
        .filter(
            kind=DeviceKind.KDS,
            revoked_at__isnull=True,
            last_seen_at__gte=now - timedelta(seconds=within_seconds),
        )
        .exists()
    )


def get_device_at_location(location: Location, device_id: UUID | str) -> Device | None:
    return Device.objects.for_location(location).filter(pk=device_id).first()


def all_locations() -> QuerySet[Location]:
    """Every location, for scheduled jobs that run per location (e.g. EOD emails)."""
    return Location.objects.select_related("organization").order_by("created_at")
