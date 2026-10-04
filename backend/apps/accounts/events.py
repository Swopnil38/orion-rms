from dataclasses import dataclass
from uuid import UUID

from apps.core.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class RoleGranted(DomainEvent):
    organization_id: UUID
    location_id: UUID | None
    user_id: int
    role: str
    actor_id: int | None


@dataclass(frozen=True, kw_only=True)
class PinChanged(DomainEvent):
    organization_id: UUID
    user_id: int
    actor_id: int | None
