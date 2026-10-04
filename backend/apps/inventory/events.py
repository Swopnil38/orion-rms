from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from apps.core.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class StockBelowReorderPoint(DomainEvent):
    organization_id: UUID
    location_id: UUID
    ingredient_id: UUID
    on_hand: Decimal
    reorder_point: Decimal


@dataclass(frozen=True, kw_only=True)
class StockCountApproved(DomainEvent):
    organization_id: UUID
    location_id: UUID
    count_id: UUID
