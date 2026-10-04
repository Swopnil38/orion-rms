from dataclasses import dataclass
from uuid import UUID

from apps.core.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class ItemAvailabilityChanged(DomainEvent):
    """An item was 86'd or un-86'd at a location (MNU-05)."""

    organization_id: UUID
    location_id: UUID
    item_id: UUID
    is_86d: bool
    reason: str
