from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db.models import Count, Prefetch, QuerySet, Sum
from django.db.models.functions import ExtractHour

from apps.core.lookups import get_or_404

from .models import (
    ACTIVE_ITEM_STATUSES,
    AppliedDiscount,
    Check,
    CheckStatus,
    Discount,
    ItemStatus,
    OrderItem,
    OrderSettings,
    ReasonCode,
)


def checks(location: Any) -> QuerySet[Check]:
    return Check.objects.filter(organization_id=location.organization_id, location=location)


def checks_with_lines(location: Any) -> QuerySet[Check]:
    return checks(location).prefetch_related(
        Prefetch("items", queryset=OrderItem.objects.order_by("sort_order", "created_at")),
        Prefetch("discounts", queryset=AppliedDiscount.objects.filter(removed_at__isnull=True)),
    )


def open_checks(
    location: Any, *, server_id: int | None = None, seating_id: UUID | None = None
) -> QuerySet[Check]:
    qs = checks_with_lines(location).filter(status=CheckStatus.OPEN).select_related("server")
    if server_id is not None:
        qs = qs.filter(server_id=server_id)
    if seating_id is not None:
        qs = qs.filter(seating_id=seating_id)
    return qs.order_by("opened_at")


def closed_checks(location: Any, *, business_day: date) -> QuerySet[Check]:
    return (
        checks_with_lines(location)
        .filter(business_day=business_day)
        .exclude(status=CheckStatus.OPEN)
        .select_related("server")
        .order_by("-closed_at")
    )


def get_check(location: Any, check_id: UUID | str, *, lock: bool = False) -> Check:
    qs = checks(location)
    if lock:
        qs = qs.select_for_update()
    return get_or_404(qs, check_id)


def get_check_detail(location: Any, check_id: UUID | str) -> Check:
    return get_or_404(checks_with_lines(location).select_related("server"), check_id)


def get_item(location: Any, item_id: UUID | str) -> OrderItem:
    return get_or_404(
        OrderItem.objects.filter(
            organization_id=location.organization_id, check_ref__location=location
        ).select_related("check_ref"),
        item_id,
    )


def items_by_ids(location: Any, item_ids: list[UUID]) -> list[OrderItem]:
    """Order items at ``location`` (for the kitchen and inventory after a send)."""
    return list(
        OrderItem.objects.filter(
            organization_id=location.organization_id,
            check_ref__location=location,
            pk__in=item_ids,
        )
        .select_related("check_ref", "check_ref__server")
        .order_by("sort_order", "created_at")
    )


def active_items(check: Check) -> QuerySet[OrderItem]:
    return OrderItem.objects.filter(check_ref=check, status__in=ACTIVE_ITEM_STATUSES)


def discounts(org: Any) -> QuerySet[Discount]:
    return Discount.objects.filter(organization=org, is_active=True).order_by("name")


def get_discount(org: Any, discount_id: UUID | str) -> Discount:
    return get_or_404(discounts(org), discount_id)


def reason_codes(org: Any, *, kind: str | None = None) -> QuerySet[ReasonCode]:
    qs = ReasonCode.objects.filter(organization=org, is_active=True)
    if kind:
        qs = qs.filter(kind=kind)
    return qs.order_by("kind", "label")


def get_reason_code(org: Any, reason_id: UUID | str) -> ReasonCode:
    return get_or_404(reason_codes(org), reason_id)


def order_settings(location: Any) -> OrderSettings:
    found = OrderSettings.objects.filter(location=location).first()
    return found or OrderSettings(organization_id=location.organization_id, location=location)


def checks_for_day(location: Any, business_day: date) -> QuerySet[Check]:
    return checks(location).filter(business_day=business_day)


def location_ids_with_waiting_courses() -> set[UUID]:
    """Locations with an open check that still has unsent or held items (NEXUS pacing)."""
    return set(
        OrderItem.objects.filter(
            check_ref__status=CheckStatus.OPEN, status__in=(ItemStatus.UNSENT, ItemStatus.HELD)
        )
        .values_list("check_ref__location_id", flat=True)
        .distinct()
    )


# --- Reporting reads (FIN-01/02) -----------------------------------------------------------------


def checks_between(location: Any, start: date, end: date) -> QuerySet[Check]:
    """Checks with business days in [start, end), any status, with server and live discounts."""
    return (
        checks(location)
        .filter(business_day__gte=start, business_day__lt=end)
        .select_related("server")
        .prefetch_related(
            Prefetch("discounts", queryset=AppliedDiscount.objects.filter(removed_at__isnull=True))
        )
    )


def items_between(location: Any, start: date, end: date) -> QuerySet[OrderItem]:
    """Order items on checks with business days in [start, end), any status."""
    return OrderItem.objects.filter(
        organization_id=location.organization_id,
        check_ref__location=location,
        check_ref__business_day__gte=start,
        check_ref__business_day__lt=end,
    ).select_related("check_ref")


_SALES_SUMS = {
    "t": Sum("total"),
    "s": Sum("service_charge_total"),
    "x": Sum("tax_total"),
    "covers": Sum("covers"),
    "checks": Count("id"),
}


def _sales_rows(qs: QuerySet[Check], key: str) -> dict[Any, dict[str, int]]:
    """One aggregate query: closed-check sales grouped by ``key`` (net = total - service - tax)."""
    rows = qs.filter(status=CheckStatus.CLOSED).values(key).order_by().annotate(**_SALES_SUMS)
    return {
        r[key]: {
            "net": int(r["t"] or 0) - int(r["s"] or 0) - int(r["x"] or 0),
            "covers": int(r["covers"] or 0),
            "checks": int(r["checks"]),
        }
        for r in rows
    }


def closed_sales_by_day(location: Any, start: date, end: date) -> dict[date, dict[str, int]]:
    """Closed-check net/covers/checks per business day in [start, end) (empty days absent)."""
    return _sales_rows(
        checks(location).filter(business_day__gte=start, business_day__lt=end), "business_day"
    )


def closed_sales_by_hour(location: Any, day: date) -> dict[int, dict[str, int]]:
    """Closed-check sales of one business day by local hour of closing (0..23)."""
    tz = ZoneInfo(location.timezone)
    qs = (
        checks(location)
        .filter(business_day=day, closed_at__isnull=False)
        .annotate(hour=ExtractHour("closed_at", tzinfo=tz))
    )
    return _sales_rows(qs, "hour")


def closed_sales_by_mode(location: Any, day: date) -> dict[str, dict[str, int]]:
    """Closed-check sales of one business day by check mode (the EOD "channel")."""
    return _sales_rows(checks(location).filter(business_day=day), "mode")


# --- Guest reads (GST-02, GST-03) ----------------------------------------------------------------


def guest_closed_checks(org: Any, guest_id: UUID | str) -> QuerySet[Check]:
    """A guest's closed checks across the organization's locations."""
    return Check.objects.filter(
        organization=org, guest_id=guest_id, status=CheckStatus.CLOSED
    ).select_related("location", "server")


def guest_favorite_items(org: Any, guest_id: UUID | str, *, limit: int = 5) -> list[dict[str, Any]]:
    """The items a guest orders most, by quantity, over closed checks (voided lines excluded)."""
    rows = (
        OrderItem.objects.filter(
            organization=org,
            check_ref__guest_id=guest_id,
            check_ref__status=CheckStatus.CLOSED,
            status__in=ACTIVE_ITEM_STATUSES,
        )
        .values("name")
        .annotate(quantity_total=Sum("quantity"))
        .order_by("-quantity_total", "name")[:limit]
    )
    return [{"name": r["name"], "quantity": int(r["quantity_total"])} for r in rows]


def check_by_id(org: Any, check_id: UUID | str) -> Check | None:
    """A check of this organization, for event handlers that only know the ID."""
    return Check.objects.filter(organization=org, pk=check_id).select_related("location").first()


def latest_discount(check: Check) -> AppliedDiscount | None:
    return AppliedDiscount.objects.filter(check_ref=check).order_by("-created_at").first()


def discount_is_active(org: Any, applied_id: UUID | str) -> bool:
    return AppliedDiscount.objects.filter(
        organization=org, pk=applied_id, removed_at__isnull=True
    ).exists()
