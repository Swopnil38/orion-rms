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


@dataclass(frozen=True, kw_only=True)
class UpsellAccepted(DomainEvent):
    """POS-10: a suggestion was added to a check (acceptance tracking)."""

    organization_id: UUID
    location_id: UUID
    check_id: UUID
    item_id: UUID
    suggested_item_id: UUID
