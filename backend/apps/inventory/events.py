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


@dataclass(frozen=True, kw_only=True)
class TransferReceived(DomainEvent):
    organization_id: UUID
    from_location_id: UUID
    to_location_id: UUID
    transfer_id: UUID
    variance_value: int  # minor units at the sender's cost; negative = arrived short
