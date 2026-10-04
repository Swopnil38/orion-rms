from dataclasses import dataclass
from datetime import date
from uuid import UUID

from apps.core.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class ShiftPublished(DomainEvent):
    organization_id: UUID
    location_id: UUID
    week_start: date
    user_ids: tuple[int, ...]


@dataclass(frozen=True, kw_only=True)
class TimeEntryClosed(DomainEvent):
    organization_id: UUID
    location_id: UUID
    entry_id: UUID
    user_id: int
    minutes: int
