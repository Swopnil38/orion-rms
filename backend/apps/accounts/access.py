from __future__ import annotations

import uuid
from typing import Any

from django.conf import settings
from rest_framework.request import Request

from apps.core.access import AccessContext
from apps.tenancy import selectors as tenancy_selectors

from . import selectors
from .models import User
from .permissions import (
    DISPLAY_DEVICE_PERMISSIONS,
    KDS_DEVICE_PERMISSIONS,
    permissions_for_roles,
)
from .sessions import MFA_PENDING_KEY, PIN_LOCATION_KEY


def resolve_location_access(request: Request, location_id: Any) -> AccessContext | None:
    try:
        location_uuid = uuid.UUID(str(location_id))
    except ValueError:
        return None
    session = request._request.session
    if session.get(MFA_PENDING_KEY):  # second factor still owed (also covers the websocket)
        return None
    pin_location = session.get(PIN_LOCATION_KEY)
    if pin_location is not None and pin_location != str(location_uuid):
        return None
    location = tenancy_selectors.get_location(location_uuid)
    if location is None:
        return None
    user = request.user
    if not isinstance(user, User):
        return None
    roles = selectors.roles_at_location(user, location)
    if not roles:
        return None
    return AccessContext(
        organization=location.organization,
        location=location,
        roles=roles,
        permissions=permissions_for_roles(roles),
    )


def resolve_device_access(request: Any, location_id: Any) -> AccessContext | None:
    """A KDS device with no signed-in user gets kitchen access, and a customer display gets the
    display feed, at its own location only."""
    raw = getattr(request, "_request", request)
    device = getattr(raw, "device", None)
    if device is None:
        token = (getattr(raw, "COOKIES", None) or {}).get(settings.ORION_DEVICE_COOKIE, "")
        device = tenancy_selectors.active_device_by_token(token) if token else None
    device_roles = {
        "kds": ("kds_device", KDS_DEVICE_PERMISSIONS),
        "display": ("display_device", DISPLAY_DEVICE_PERMISSIONS),
    }
    if device is None or device.kind not in device_roles:
        return None
    if str(device.location_id) != str(location_id):
        return None
    role, device_permissions = device_roles[device.kind]
    location = tenancy_selectors.get_location(device.location_id)
    if location is None:
        return None
    return AccessContext(
        organization=location.organization,
        location=location,
        roles=frozenset({role}),
        permissions=device_permissions,
    )
