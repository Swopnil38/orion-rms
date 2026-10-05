"""Reads for key management and for the public REST API (INT-10).

Public payloads are explicit dicts so the contract does not change when internal models do, and
they carry no staff or guest personal data. Every read is scoped to the key's organization.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from django.db.models import QuerySet

from apps.core import errors
from apps.core.lookups import get_or_404
from apps.inventory import selectors as inventory
from apps.menu import selectors as menu
from apps.orders import selectors as orders
from apps.reporting import selectors as reporting
from apps.tenancy import selectors as tenancy

from .models import ApiKey, WebhookDelivery, WebhookEndpoint

MAX_SALES_DAYS = 31


# --- Management ----------------------------------------------------------------------------------


def api_keys(org: Any) -> QuerySet[ApiKey]:
    return ApiKey.objects.filter(organization=org).order_by("-created_at")


def get_api_key(org: Any, key_id: UUID | str) -> ApiKey:
    return get_or_404(ApiKey.objects.filter(organization=org), key_id)


def endpoints(org: Any) -> QuerySet[WebhookEndpoint]:
    return WebhookEndpoint.objects.filter(organization=org, deleted_at__isnull=True).order_by(
        "-created_at"
    )


def get_endpoint(org: Any, endpoint_id: UUID | str) -> WebhookEndpoint:
    return get_or_404(endpoints(org), endpoint_id)


def deliveries(
    org: Any, *, endpoint_id: UUID | None = None, status: str | None = None
) -> QuerySet[WebhookDelivery]:
    qs = WebhookDelivery.objects.filter(organization=org).select_related("endpoint")
    if endpoint_id is not None:
        qs = qs.filter(endpoint_id=endpoint_id)
    if status:
        qs = qs.filter(status=status)
    return qs.order_by("-created_at")


def get_delivery(org: Any, delivery_id: UUID | str) -> WebhookDelivery:
    return get_or_404(deliveries(org), delivery_id)


def attempts_for(delivery: WebhookDelivery) -> list[Any]:
    from .models import WebhookAttempt

    return list(WebhookAttempt.objects.filter(delivery=delivery).order_by("number"))


# --- Public reads --------------------------------------------------------------------------------


def public_locations(org: Any) -> list[dict[str, Any]]:
    return [
        {
            "id": loc.id,
            "name": loc.name,
            "timezone": loc.timezone,
            "currency": loc.currency,
        }
        for loc in tenancy.locations_for_scopes(org_ids=[org.id], location_ids=[])
    ]


def location_in_org(org: Any, location_id: str | None) -> Any:
    """The location named by the ``location`` query parameter, which must belong to ``org``."""
    if not location_id:
        raise errors.ValidationError(fields={"location": ["Pass the location id."]})
    try:
        location = tenancy.get_location(UUID(location_id))
    except ValueError:
        raise errors.ValidationError(fields={"location": ["Invalid id."]}) from None
    if location is None or location.organization_id != org.id:
        raise errors.NotFound()
    return location


def public_menu(location: Any, *, at: datetime) -> dict[str, Any]:
    catalog = menu.catalog_for_location(location, at=at)
    return {
        "currency": catalog.currency,
        "menus": [{"id": m.id, "name": m.name} for m in catalog.menus],
        "categories": [
            {"id": c.id, "menu_id": c.menu_id, "name": c.name} for c in catalog.categories
        ],
        "items": [
            {
                "id": i.id,
                "category_id": i.category_id,
                "name": i.name,
                "description": i.description,
                "price": i.price,
                "is_86d": i.is_86d,
                "allergens": i.allergens,
                "dietary_tags": i.dietary_tags,
            }
            for i in catalog.items
        ],
    }


def public_checks(
    location: Any, *, business_day: date, limit: int, offset: int
) -> tuple[list[dict[str, Any]], int]:
    qs = orders.closed_checks(location, business_day=business_day)
    total = qs.count()
    rows = []
    for c in qs[offset : offset + limit]:
        rows.append(
            {
                "id": c.id,
                "number": c.number,
                "business_day": c.business_day,
                "mode": c.mode,
                "status": c.status,
                "covers": c.covers,
                "opened_at": c.opened_at,
                "closed_at": c.closed_at,
                "subtotal": int(c.subtotal),
                "discount_total": int(c.discount_total),
                "service_charge_total": int(c.service_charge_total),
                "tax_total": int(c.tax_total),
                "total": int(c.total),
                "tip_total": int(c.tip_total),
                "lines": [
                    {
                        "item_id": i.item_id,
                        "name": i.name,
                        "quantity": i.quantity,
                        "unit_price": int(i.unit_price),
                        "line_total": int(i.line_total),
                        "status": i.status,
                    }
                    for i in c.items.all()
                    if i.status in ("sent", "unsent", "held")
                ],
            }
        )
    return rows, total


def public_sales(location: Any, *, start: date, end: date) -> list[dict[str, Any]]:
    if end < start:
        raise errors.ValidationError(fields={"end": ["The end is before the start."]})
    if (end - start).days >= MAX_SALES_DAYS:
        raise errors.ValidationError(fields={"end": [f"Pick at most {MAX_SALES_DAYS} days."]})
    out = []
    day = start
    while day <= end:
        eod = reporting.end_of_day(location, day)
        t = eod.totals
        out.append(
            {
                "business_day": day,
                "checks": t.checks,
                "covers": t.covers,
                "gross": t.gross,
                "discounts": t.discounts,
                "net": t.net,
                "tax": t.tax,
                "tips": t.tips,
                "service_charges": t.service_charges,
                "by_category": [
                    {"category": r.label, "quantity": r.quantity, "net": r.net}
                    for r in eod.by_category
                ],
                "by_tender": [
                    {"tender": r.tender, "amount": r.amount, "refunds": r.refunds}
                    for r in eod.by_tender
                ],
            }
        )
        day += timedelta(days=1)
    return out


def public_inventory(location: Any) -> list[dict[str, Any]]:
    return [
        {
            "ingredient_id": row.ingredient.id,
            "name": row.ingredient.name,
            "base_unit": row.ingredient.base_unit,
            "on_hand": str(row.on_hand),
            "reorder_point": str(row.stock.reorder_point) if row.stock else "0",
            "below_reorder": row.below_reorder,
        }
        for row in inventory.stock_rows(location)
    ]
