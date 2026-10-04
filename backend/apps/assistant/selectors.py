"""Read side of the assistant: its own conversations, and the read-only data its tools return.

The data functions here are the only way the assistant sees restaurant data. They call other
domains' selectors, always scoped to one location, and return small JSON-able dicts (counts
and money in minor units, no staff or guest identities unless the tool asks and may).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db.models import QuerySet

from apps.core.lookups import get_or_404
from apps.core.time import business_day_bounds
from apps.floor import selectors as floor
from apps.intelligence import selectors as intelligence
from apps.inventory import selectors as inventory
from apps.orders import selectors as orders
from apps.staff import selectors as staff

from .models import AssistantMessage, AssistantUsage, Conversation, ToolCall

# --- Conversations -------------------------------------------------------------------------------


def conversations(location: Any, user: Any) -> QuerySet[Conversation]:
    """The asking user's own conversations at this location (nobody sees anyone else's)."""
    return Conversation.objects.filter(
        organization_id=location.organization_id, location=location, user=user
    ).order_by("-created_at")


def get_conversation(location: Any, user: Any, conversation_id: UUID | str) -> Conversation:
    return get_or_404(conversations(location, user), conversation_id)


def messages(conversation: Conversation) -> QuerySet[AssistantMessage]:
    return AssistantMessage.objects.filter(
        organization_id=conversation.organization_id,
        location_id=conversation.location_id,
        conversation=conversation,
    ).order_by("created_at", "id")


def tool_calls(conversation: Conversation) -> QuerySet[ToolCall]:
    return ToolCall.objects.filter(
        organization_id=conversation.organization_id,
        location_id=conversation.location_id,
        conversation=conversation,
    ).order_by("created_at", "id")


def usage_for(organization_id: UUID, month: date) -> AssistantUsage | None:
    return AssistantUsage.objects.filter(organization_id=organization_id, month=month).first()


# --- Data for tools ------------------------------------------------------------------------------


def _net(total: int, service_charge: int, tax: int) -> int:
    """Same rule as reporting: net = total - service charge - tax."""
    return int(total) - int(service_charge) - int(tax)


def sales_summary(location: Any, start: date, end: date) -> dict[str, Any]:
    """Closed-check sales for business days ``start``..``end`` (inclusive), totals and by day."""
    totals = {"net": 0, "gross": 0, "discounts": 0, "tax": 0, "tips": 0, "checks": 0, "covers": 0}
    by_day: dict[date, dict[str, int]] = {}
    for c in orders.checks_between(location, start, end + timedelta(days=1)):
        if c.status != "closed":
            continue
        net = _net(c.total, c.service_charge_total, c.tax_total)
        row = by_day.setdefault(c.business_day, {"net": 0, "checks": 0, "covers": 0})
        row["net"] += net
        row["checks"] += 1
        row["covers"] += c.covers
        totals["net"] += net
        totals["gross"] += net + int(c.discount_total)
        totals["discounts"] += int(c.discount_total)
        totals["tax"] += int(c.tax_total)
        totals["tips"] += int(c.tip_total)
        totals["checks"] += 1
        totals["covers"] += c.covers
    totals["average_check"] = totals["net"] // totals["checks"] if totals["checks"] else 0
    return {
        "currency": location.currency,
        "totals": totals,
        "by_day": [{"business_day": d.isoformat(), **v} for d, v in sorted(by_day.items())],
    }


def top_items(location: Any, start: date, end: date, *, limit: int, by: str) -> dict[str, Any]:
    rows: dict[UUID, dict[str, Any]] = {}
    for i in orders.items_between(location, start, end + timedelta(days=1)):
        if i.status in ("voided", "removed") or i.check_ref.status == "voided":
            continue
        row = rows.setdefault(i.item_id, {"name": i.name, "quantity": 0, "net": 0})
        row["quantity"] += i.quantity
        row["net"] += _net(i.line_total, i.line_service_charge, i.line_tax)
    key = "net" if by == "net" else "quantity"
    ranked = sorted(rows.values(), key=lambda r: (-r[key], r["name"]))[:limit]
    return {"currency": location.currency, "ranked_by": key, "items": ranked}


def waste_report(location: Any, start: date, end: date) -> dict[str, Any]:
    since, _ = business_day_bounds(location, start)
    _, until = business_day_bounds(location, end)
    total = 0
    by_reason: dict[str, int] = defaultdict(int)
    by_what: dict[str, dict[str, Any]] = {}
    count = 0
    for w in inventory.waste_entries(location, since=since).filter(created_at__lt=until):
        cost = int(w.cost)
        total += cost
        count += 1
        by_reason[w.reason] += cost
        name = w.item.name if w.item else (w.ingredient.name if w.ingredient else "")
        row = by_what.setdefault(name, {"name": name, "entries": 0, "cost": 0})
        row["entries"] += 1
        row["cost"] += cost
    return {
        "currency": location.currency,
        "entries": count,
        "total_cost": total,
        "by_reason": dict(sorted(by_reason.items())),
        "top": sorted(by_what.values(), key=lambda r: (-r["cost"], r["name"]))[:10],
    }


def labor_summary(location: Any, start: date, end: date, *, with_cost: bool) -> dict[str, Any]:
    """Worked hours by role (no names); cost and labor % only for viewers of financials."""
    stop = end + timedelta(days=1)
    minutes = staff.hours_by_user(location, start, stop)
    roles = staff.roles_by_user(location, list(minutes), start, stop)
    by_role: dict[str, dict[str, int]] = {}
    for uid, mins in minutes.items():
        row = by_role.setdefault(roles.get(uid, "unknown"), {"people": 0, "minutes": 0})
        row["people"] += 1
        row["minutes"] += mins
    out: dict[str, Any] = {
        "total_hours": str(round(Decimal(sum(minutes.values())) / 60, 1)),
        "people": len(minutes),
        "by_role": [
            {"role": r, "people": v["people"], "hours": str(round(Decimal(v["minutes"]) / 60, 1))}
            for r, v in sorted(by_role.items())
        ],
    }
    if with_cost:
        cost = staff.labor_cost(location, start, stop)
        net = sales_summary(location, start, end)["totals"]["net"]
        out["currency"] = location.currency
        out["labor_cost"] = cost
        out["net_sales"] = net
        out["labor_percent"] = (
            str(round(Decimal(cost) * 100 / Decimal(net), 1)) if net > 0 else None
        )
    return out


def stock_levels(
    location: Any, *, below_reorder_only: bool, search: str, limit: int
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    total = 0
    for r in inventory.stock_rows(location):
        if below_reorder_only and not r.below_reorder:
            continue
        if search and search.lower() not in r.ingredient.name.lower():
            continue
        total += 1
        if len(rows) >= limit:
            continue
        rows.append(
            {
                "ingredient_id": str(r.ingredient.id),
                "name": r.ingredient.name,
                "unit": r.ingredient.base_unit,
                "on_hand": str(r.on_hand),
                "par_level": str(r.stock.par_level) if r.stock else "0",
                "reorder_point": str(r.stock.reorder_point) if r.stock else "0",
                "below_reorder": r.below_reorder,
                "preferred_supplier_id": (
                    str(r.ingredient.preferred_supplier_id)
                    if r.ingredient.preferred_supplier_id
                    else None
                ),
            }
        )
    return {"matching": total, "shown": len(rows), "ingredients": rows}


def reservations_for(location: Any, day: date, *, with_guests: bool) -> dict[str, Any]:
    """The day's book. Guest identity only when ``with_guests``; guest-written notes are
    returned in ``untrusted_guest_text`` fields so the model treats them as data."""
    by_status: dict[str, int] = defaultdict(int)
    by_hour: dict[str, int] = defaultdict(int)
    rows = []
    covers = 0
    zone = ZoneInfo(location.timezone)
    for r in floor.reservations_for_day(location, day):
        by_status[r.status] += 1
        local = r.starts_at.astimezone(zone)
        if r.status not in ("canceled", "no_show"):
            covers += r.party_size
            by_hour[local.strftime("%H:00")] += r.party_size
        row: dict[str, Any] = {
            "time": local.strftime("%H:%M"),
            "party_size": r.party_size,
            "status": r.status,
            "occasion": r.occasion,
            "tags": list(r.tags),
        }
        if with_guests:
            row["guest_name"] = f"{r.guest.first_name} {r.guest.last_name}".strip()
            row["guest_visits"] = r.guest.visit_count
            if r.notes:
                row["untrusted_guest_text"] = r.notes[:300]
        rows.append(row)
    return {
        "reservations": len(rows),
        "expected_covers": covers,
        "by_status": dict(sorted(by_status.items())),
        "covers_by_hour": dict(sorted(by_hour.items())),
        "list": rows[:60],
    }


def open_recommendations(
    location: Any, permissions: Iterable[str], *, limit: int
) -> dict[str, Any]:
    qs = intelligence.feed(location, permissions)
    rows = [
        {
            "id": str(r.id),
            "domain": r.domain,
            "kind": r.kind,
            "severity": r.severity,
            "title": r.title,
            "explanation": r.explanation,
            "created_at": r.created_at.isoformat(),
            "source": r.source,
        }
        for r in qs[:limit]
    ]
    return {"open": qs.count(), "shown": len(rows), "recommendations": rows}


def shifts_for(location: Any, day: date) -> dict[str, Any]:
    """Scheduled shifts starting on a business day, so a schedule change can be drafted."""
    start, end = business_day_bounds(location, day)
    zone = ZoneInfo(location.timezone)
    rows = [
        {
            "shift_id": str(s.id),
            "user_id": s.user_id,
            "staff_name": s.user.full_name if s.user else None,
            "role": s.role,
            "starts_at": s.starts_at.astimezone(zone).isoformat(),
            "ends_at": s.ends_at.astimezone(zone).isoformat(),
            "status": s.status,
        }
        for s in staff.shifts(location)
        .filter(starts_at__gte=start, starts_at__lt=end)
        .select_related("user")
        .order_by("starts_at")
    ]
    return {"shifts": rows}


def staff_roles(location: Any) -> dict[int, frozenset[str]]:
    """User id -> roles for everyone with a role at the location."""
    return {m.user.pk: m.roles for m in staff.staff_at(location)}
