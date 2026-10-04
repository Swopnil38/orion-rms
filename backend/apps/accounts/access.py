from __future__ import annotations

import uuid
from typing import Any

from rest_framework.request import Request

from apps.core.access import AccessContext
from apps.tenancy import selectors as tenancy_selectors

from . import selectors
from .models import User
from .permissions import permissions_for_roles
from .sessions import PIN_LOCATION_KEY


def resolve_location_access(request: Request, location_id: Any) -> AccessContext | None:
    try:
        location_uuid = uuid.UUID(str(location_id))
    except ValueError:
        return None
    pin_location = request._request.session.get(PIN_LOCATION_KEY)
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
