from __future__ import annotations

from typing import Any
from uuid import UUID

from django.db import transaction

from apps.core.context import current_request_id

from .models import AuditEntry


@transaction.atomic
def record(
    *,
    organization_id: UUID,
    action: str,
    object_type: str,
    object_id: str,
    location_id: UUID | None = None,
    actor_id: int | None = None,
    device_id: UUID | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    reason: str = "",
) -> AuditEntry:
    return AuditEntry.objects.create(
        organization_id=organization_id,
        location_id=location_id,
        actor_id=actor_id,
        device_id=device_id,
        action=action,
        object_type=object_type,
        object_id=str(object_id),
        before=before,
        after=after,
        reason=reason,
        request_id=current_request_id(),
    )
