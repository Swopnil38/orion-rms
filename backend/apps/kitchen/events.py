from dataclasses import dataclass
from uuid import UUID

from apps.core.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class TicketCreated(DomainEvent):
    organization_id: UUID
    location_id: UUID
    ticket_id: UUID
    station_id: UUID


@dataclass(frozen=True, kw_only=True)
class TicketCompleted(DomainEvent):
    organization_id: UUID
    location_id: UUID
    ticket_id: UUID
    check_id: UUID
    station_id: UUID
    seconds: int
