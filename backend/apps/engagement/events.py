from dataclasses import dataclass
from uuid import UUID

from apps.core.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class PointsChanged(DomainEvent):
    organization_id: UUID
    guest_id: UUID
    kind: str
    points: int
    tier: str
    tier_changed: bool


@dataclass(frozen=True, kw_only=True)
class FeedbackReceived(DomainEvent):
    """A guest answered a survey. Carries no guest text; read the feedback row if needed."""

    organization_id: UUID
    location_id: UUID
    feedback_id: UUID
    rating: int
    low: bool


@dataclass(frozen=True, kw_only=True)
class CampaignSent(DomainEvent):
    organization_id: UUID
    location_id: UUID
    campaign_id: UUID
    sent: int
    skipped: int
