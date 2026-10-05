"""Reads for channel partners. Everything except ``connection_by_store`` (inbound routing) is
scoped to a location."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from django.db.models import QuerySet

from apps.core.lookups import get_or_404

from .models import (
    DELIVERY_PROVIDERS,
    DeliveryOrder,
    ExternalMapping,
    GoogleBooking,
    JobStatus,
    OutboundJob,
    PartnerConnection,
)


def connections(location: Any) -> QuerySet[PartnerConnection]:
    return PartnerConnection.objects.for_location(location).order_by("provider")


def get_connection(location: Any, connection_id: UUID | str) -> PartnerConnection:
    return get_or_404(connections(location), connection_id)


def delivery_connections(location_id: UUID) -> list[PartnerConnection]:
    """Enabled delivery connections at a location (for outbound sync)."""
    return list(
        PartnerConnection.objects.filter(
            location_id=location_id, enabled=True, provider__in=DELIVERY_PROVIDERS
        )
    )


def google_connections() -> list[PartnerConnection]:
    return list(PartnerConnection.objects.filter(provider="google_reserve", enabled=True))


def connection_by_store(provider: str, store_id: str) -> PartnerConnection | None:
    """Route an inbound request to its connection. The caller must still verify the signature
    with that connection's secret before trusting anything in the request."""
    return (
        PartnerConnection.objects.filter(provider=provider, store_id=store_id, enabled=True)
        .select_related("location")
        .first()
    )


def mappings(
    connection: PartnerConnection, *, unmapped_only: bool = False
) -> QuerySet[ExternalMapping]:
    qs = ExternalMapping.objects.filter(
        organization_id=connection.organization_id, connection=connection
    ).select_related("item", "option")
    if unmapped_only:
        qs = qs.filter(item__isnull=True, option__isnull=True)
    return qs.order_by("kind", "external_name", "external_id")


def location_mappings(location: Any, *, unmapped_only: bool = False) -> QuerySet[ExternalMapping]:
    qs = ExternalMapping.objects.filter(
        organization_id=location.organization_id, connection__location=location
    ).select_related("item", "option", "connection")
    if unmapped_only:
        qs = qs.filter(item__isnull=True, option__isnull=True)
    return qs.order_by("connection__provider", "kind", "external_name")


def get_mapping(location: Any, mapping_id: UUID | str) -> ExternalMapping:
    return get_or_404(location_mappings(location), mapping_id)


def mapping_lookup(connection: PartnerConnection, kind: str) -> dict[str, ExternalMapping]:
    return {
        m.external_id: m
        for m in ExternalMapping.objects.filter(
            organization_id=connection.organization_id, connection=connection, kind=kind
        )
    }


def delivery_orders(location: Any, *, status: str | None = None) -> QuerySet[DeliveryOrder]:
    qs = DeliveryOrder.objects.for_location(location).select_related("connection", "check_ref")
    if status:
        qs = qs.filter(status=status)
    return qs


def get_delivery_order(location: Any, order_id: UUID | str) -> DeliveryOrder:
    return get_or_404(delivery_orders(location), order_id)


def delivery_order_for_check(check_id: UUID) -> DeliveryOrder | None:
    return DeliveryOrder.objects.filter(check_ref_id=check_id).select_related("location").first()


def jobs(location: Any, *, status: str | None = None) -> QuerySet[OutboundJob]:
    qs = OutboundJob.objects.for_location(location).select_related("connection")
    if status:
        qs = qs.filter(status=status)
    return qs.order_by("-created_at")


def get_job(location: Any, job_id: UUID | str) -> OutboundJob:
    return get_or_404(jobs(location), job_id)


def due_job_ids(now: datetime, *, limit: int = 100) -> list[UUID]:
    return list(
        OutboundJob.objects.filter(status=JobStatus.PENDING, next_attempt_at__lte=now)
        .order_by("created_at")
        .values_list("id", flat=True)[:limit]
    )


def has_pending_job(connection: PartnerConnection, kind: str) -> bool:
    return OutboundJob.objects.filter(
        connection=connection, kind=kind, status=JobStatus.PENDING
    ).exists()


def google_booking(connection: PartnerConnection, booking_id: str) -> GoogleBooking | None:
    return (
        GoogleBooking.objects.filter(connection=connection, booking_id=booking_id)
        .select_related("reservation", "reservation__guest")
        .first()
    )


def google_booking_by_token(connection: PartnerConnection, token: str) -> GoogleBooking | None:
    return (
        GoogleBooking.objects.filter(connection=connection, idempotency_token=token)
        .select_related("reservation", "reservation__guest")
        .first()
    )


def google_bookings(location: Any) -> QuerySet[GoogleBooking]:
    return (
        GoogleBooking.objects.for_location(location)
        .select_related("reservation")
        .order_by("-created_at")
    )
