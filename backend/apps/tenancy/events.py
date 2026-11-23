from dataclasses import dataclass
from uuid import UUID

from apps.core.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class DeviceRegistered(DomainEvent):
    organization_id: UUID
    location_id: UUID
    device_id: UUID
    kind: str
    registered_via_code_by: int | None


@dataclass(frozen=True, kw_only=True)
class DeviceRevoked(DomainEvent):
    organization_id: UUID
    location_id: UUID
    device_id: UUID
    actor_id: int | None


@dataclass(frozen=True, kw_only=True)
class LocationProfileUpdated(DomainEvent):
    organization_id: UUID
    location_id: UUID
    actor_id: int | None
    before: dict[str, str]
    after: dict[str, str]
