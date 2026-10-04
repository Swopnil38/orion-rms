from dataclasses import dataclass
from uuid import UUID

from apps.core.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class PaymentSucceeded(DomainEvent):
    organization_id: UUID
    location_id: UUID
    check_id: UUID
    payment_id: UUID
    tender: str
    amount: int
    tip: int


@dataclass(frozen=True, kw_only=True)
class PaymentFailed(DomainEvent):
    organization_id: UUID
    location_id: UUID
    check_id: UUID
    payment_id: UUID
    failure_code: str


@dataclass(frozen=True, kw_only=True)
class PaymentRefunded(DomainEvent):
    organization_id: UUID
    location_id: UUID
    check_id: UUID
    payment_id: UUID
    refund_id: UUID
    amount: int
