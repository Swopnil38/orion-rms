from dataclasses import dataclass
from uuid import UUID

from apps.core.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class ReservationChanged(DomainEvent):
    organization_id: UUID
    location_id: UUID
    reservation_id: UUID
    status: str


@dataclass(frozen=True, kw_only=True)
class SeatingClosed(DomainEvent):
    organization_id: UUID
    location_id: UUID
    seating_id: UUID
