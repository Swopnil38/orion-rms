from dataclasses import dataclass
from uuid import UUID

from apps.core.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class OrderItemsSent(DomainEvent):
    """Items were released to the kitchen (send, fire course, fire-at, counter close)."""

    organization_id: UUID
    location_id: UUID
    check_id: UUID
    item_ids: tuple[UUID, ...]


@dataclass(frozen=True, kw_only=True)
class OrderItemVoided(DomainEvent):
    organization_id: UUID
    location_id: UUID
    check_id: UUID
    item_id: UUID
    was_sent: bool
    actor_id: int | None
    approved_by_id: int | None
    reason: str


@dataclass(frozen=True, kw_only=True)
class CheckClosed(DomainEvent):
    organization_id: UUID
    location_id: UUID
    check_id: UUID
    total: int
    server_id: int


@dataclass(frozen=True, kw_only=True)
class CheckReopened(DomainEvent):
    organization_id: UUID
    location_id: UUID
    check_id: UUID


@dataclass(frozen=True, kw_only=True)
class CheckVoided(DomainEvent):
    organization_id: UUID
    location_id: UUID
    check_id: UUID


@dataclass(frozen=True, kw_only=True)
class CheckChanged(DomainEvent):
    """Lines, totals or status of an open check changed (the customer display follows it)."""

    organization_id: UUID
    location_id: UUID
    check_id: UUID
    version: int
