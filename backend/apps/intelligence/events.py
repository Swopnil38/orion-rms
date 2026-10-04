from dataclasses import dataclass
from uuid import UUID

from apps.core.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class RecommendationCreated(DomainEvent):
    organization_id: UUID
    location_id: UUID
    recommendation_id: UUID
    domain: str
    kind: str
    severity: str
