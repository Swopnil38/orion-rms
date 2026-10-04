"""The assistant's tool catalogue (AI-ASSIST-01, Architecture §7.6).

Each tool declares the permission it needs and runs with the *asking user's* permissions at
the conversation's location. Tools the user lacks are never offered to the model; a call to
one anyway returns an error result. Read tools wrap ``selectors`` only. The two draft tools
are the only tools that write, and they only create a ``Recommendation`` (source
``assistant``) that a person approves in the normal alerts UI; nothing else changes.

Every read result carries ``data_range`` so the answer can cite what it looked at.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

from django.utils import timezone

from apps.accounts import permissions as perms
from apps.audit import services as audit
from apps.core import errors
from apps.core.time import business_day
from apps.intelligence import services as intelligence
from apps.inventory import selectors as inventory
from apps.staff import selectors as staff

from . import selectors

MAX_RANGE_DAYS = 92
MODEL_VERSION = "assistant-v1"
SHIFT_CHANGE_KIND = "assistant.shift_change"
PO_KIND = "atlas.purchase_order"  # approved by the existing ATLAS executor


class ToolError(Exception):
    """A tool could not run with this input; the message goes back to the model."""


@dataclass(frozen=True)
class ToolContext:
    location: Any
    user: Any
    permissions: frozenset[str]
    conversation_id: str
    tool_use_id: str


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    permission: str
    input_schema: dict[str, Any]
    run: Callable[[ToolContext, dict[str, Any]], dict[str, Any]]
    drafts: bool = False  # creates a draft for human approval (the only kind that writes)

    def definition(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
        }


@dataclass
class Catalogue:
    tools: dict[str, Tool] = field(default_factory=dict)

    def add(self, tool: Tool) -> None:
        self.tools[tool.name] = tool

    def for_permissions(self, granted: frozenset[str]) -> list[Tool]:
        return [t for t in self.tools.values() if t.permission in granted]


CATALOGUE = Catalogue()

# --- Input helpers -------------------------------------------------------------------------------


def _today(ctx: ToolContext) -> date:
    return business_day(ctx.location, timezone.now())


def _date(args: dict[str, Any], key: str, default: date) -> date:
    raw = args.get(key)
    if raw in (None, ""):
        return default
    try:
        return date.fromisoformat(str(raw))
    except ValueError:
        raise ToolError(f"{key} must be a date like 2026-10-04.") from None


def _range(ctx: ToolContext, args: dict[str, Any]) -> tuple[date, date]:
    today = _today(ctx)
    start = _date(args, "start", today)
    end = _date(args, "end", start)
    if end < start:
        raise ToolError("end must be on or after start.")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise ToolError(f"Ask for at most {MAX_RANGE_DAYS} days at a time.")
    return start, end


def _cited(start: date, end: date, data: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {
        "data_range": {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "basis": "business days, inclusive",
            **extra,
        },
        **data,
    }


def _int(args: dict[str, Any], key: str, default: int, lo: int, hi: int) -> int:
    try:
        value = int(args.get(key, default))
    except (TypeError, ValueError):
        raise ToolError(f"{key} must be a whole number.") from None
    return max(lo, min(hi, value))


def _aware(raw: Any, ctx: ToolContext, key: str) -> datetime:
    try:
        value = datetime.fromisoformat(str(raw))
    except ValueError:
        raise ToolError(f"{key} must be a date-time like 2026-10-04T17:00.") from None
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo(ctx.location.timezone))
    return value


RANGE_PROPS: dict[str, Any] = {
    "start": {"type": "string", "description": "First business day, YYYY-MM-DD."},
    "end": {"type": "string", "description": "Last business day (inclusive), YYYY-MM-DD."},
}
RANGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": RANGE_PROPS,
    "required": ["start", "end"],
}

# --- Read tools ----------------------------------------------------------------------------------


def _sales_summary(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    start, end = _range(ctx, args)
    return _cited(start, end, selectors.sales_summary(ctx.location, start, end))


def _top_items(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    start, end = _range(ctx, args)
    limit = _int(args, "limit", 10, 1, 25)
    by = "net" if args.get("by") == "net" else "quantity"
    return _cited(start, end, selectors.top_items(ctx.location, start, end, limit=limit, by=by))


def _waste_report(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    start, end = _range(ctx, args)
    return _cited(start, end, selectors.waste_report(ctx.location, start, end))


def _labor_summary(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    start, end = _range(ctx, args)
    with_cost = perms.REPORTS_VIEW in ctx.permissions
    data = selectors.labor_summary(ctx.location, start, end, with_cost=with_cost)
    return _cited(start, end, data, labor_cost_included=with_cost)


def _stock_levels(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    data = selectors.stock_levels(
        ctx.location,
        below_reorder_only=bool(args.get("below_reorder_only", False)),
        search=str(args.get("search", ""))[:60],
        limit=_int(args, "limit", 30, 1, 60),
    )
    return {"data_range": {"as_of": timezone.now().isoformat(), "basis": "live on-hand"}, **data}


def _reservations_for(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    day = _date(args, "day", _today(ctx))
    wants_guests = bool(args.get("include_guest_details", False))
    with_guests = wants_guests and perms.GUESTS_VIEW in ctx.permissions
    data = selectors.reservations_for(ctx.location, day, with_guests=with_guests)
    note = (
        "guest details withheld: you do not have the guest permission"
        if wants_guests and not with_guests
        else None
    )
    out = _cited(day, day, data, guest_details_included=with_guests)
    if note:
        out["note"] = note
    return out


def _recommendations_open(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    data = selectors.open_recommendations(
        ctx.location, ctx.permissions, limit=_int(args, "limit", 10, 1, 25)
    )
    return {"data_range": {"as_of": timezone.now().isoformat(), "basis": "open alerts"}, **data}


def _shifts_for(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    day = _date(args, "day", _today(ctx))
    return _cited(day, day, selectors.shifts_for(ctx.location, day))


DAY_PROPS: dict[str, Any] = {"day": {"type": "string", "description": "Business day, YYYY-MM-DD."}}
DAY_SCHEMA: dict[str, Any] = {"type": "object", "properties": DAY_PROPS, "required": ["day"]}

for _tool in (
    Tool(
        "sales_summary",
        "Net and gross sales, discounts, tax, tips, checks and covers for closed checks over a "
        "range of business days, with a per-day breakdown. Money is in minor units (cents).",
        perms.REPORTS_VIEW,
        RANGE_SCHEMA,
        _sales_summary,
    ),
    Tool(
        "top_items",
        "Best-selling menu items over a range of business days, ranked by quantity or by net "
        "sales (minor units).",
        perms.REPORTS_VIEW,
        {
            "type": "object",
            "properties": {
                **RANGE_PROPS,
                "by": {"type": "string", "enum": ["quantity", "net"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25},
            },
            "required": ["start", "end"],
        },
        _top_items,
    ),
    Tool(
        "waste_report",
        "Logged waste over a range of business days: total cost (minor units), cost by reason, "
        "and the most-wasted items and ingredients.",
        perms.INVENTORY_VIEW,
        RANGE_SCHEMA,
        _waste_report,
    ),
    Tool(
        "labor_summary",
        "Hours worked by role over a range of business days. Includes labor cost and labor % "
        "of net sales only when the user may see financials.",
        perms.STAFF_VIEW,
        RANGE_SCHEMA,
        _labor_summary,
    ),
    Tool(
        "stock_levels",
        "Current on-hand stock per ingredient with par and reorder point. Filter to items at or "
        "below their reorder point, or by name.",
        perms.INVENTORY_VIEW,
        {
            "type": "object",
            "properties": {
                "below_reorder_only": {"type": "boolean"},
                "search": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 60},
            },
        },
        _stock_levels,
    ),
    Tool(
        "reservations_for",
        "The reservation book for one business day: counts, expected covers, covers by hour and "
        "the list. Guest names only with include_guest_details=true and only if permitted; ask "
        "for them only when the user explicitly asks about specific guests.",
        perms.FLOOR_VIEW,
        {
            "type": "object",
            "properties": {
                **DAY_PROPS,
                "include_guest_details": {"type": "boolean"},
            },
            "required": ["day"],
        },
        _reservations_for,
    ),
    Tool(
        "recommendations_open",
        "Open ORION alerts and recommendations this user can see (title, severity, explanation).",
        perms.ALERTS_VIEW,
        {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1}}},
        _recommendations_open,
    ),
    Tool(
        "shifts_for",
        "Scheduled shifts starting on one business day, with shift ids and staff user ids, for "
        "drafting a schedule change.",
        perms.STAFF_VIEW,
        DAY_SCHEMA,
        _shifts_for,
    ),
):
    CATALOGUE.add(_tool)

# --- Draft tools (create a Recommendation, nothing else) -----------------------------------------


def _draft_audit(ctx: ToolContext, rec: Any, kind: str) -> None:
    audit.record(
        organization_id=ctx.location.organization_id,
        location_id=ctx.location.id,
        actor_id=ctx.user.pk,
        action="assistant.draft_created",
        object_type="recommendation",
        object_id=str(rec.id),
        after={"kind": kind, "conversation_id": ctx.conversation_id},
    )


def _draft_purchase_order(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    org = ctx.location.organization
    try:
        supplier = inventory.get_supplier(org, str(args.get("supplier_id", "")))
    except errors.NotFound:
        raise ToolError("No supplier with that id.") from None
    raw_lines = args.get("lines")
    if not isinstance(raw_lines, list) or not raw_lines:
        raise ToolError("Add at least one line.")
    lines = []
    for raw in raw_lines[:50]:
        if not isinstance(raw, dict):
            raise ToolError("Each line needs ingredient_id and quantity.")
        try:
            ingredient = inventory.get_ingredient(org, str(raw.get("ingredient_id", "")))
        except errors.NotFound:
            raise ToolError("No ingredient with that id.") from None
        try:
            quantity = Decimal(str(raw.get("quantity")))
        except InvalidOperation:
            raise ToolError("quantity must be a number.") from None
        if not quantity.is_finite() or quantity <= 0:
            raise ToolError("quantity must be more than zero.")
        line: dict[str, Any] = {
            "ingredient_id": str(ingredient.id),
            "ingredient": ingredient.name,
            "unit": ingredient.base_unit,
            "quantity": str(quantity),
        }
        if raw.get("purchase_unit_id"):
            try:
                unit = inventory.get_purchase_unit(ingredient, str(raw["purchase_unit_id"]))
            except errors.NotFound:
                raise ToolError("No purchase unit with that id for this ingredient.") from None
            line["purchase_unit_id"] = str(unit.id)
            line["unit"] = unit.name
        lines.append(line)
    reason = str(args.get("reason", ""))[:300]
    summary = ", ".join(f"{li['quantity']} {li['unit']} {li['ingredient']}" for li in lines)
    rec = intelligence.recommend(
        location=ctx.location,
        domain="atlas",
        kind=PO_KIND,
        title=f"Draft order from {supplier.name} (from ORION Assistant)",
        explanation=f"Drafted by the ORION Assistant at {ctx.user.full_name}'s request: "
        f"{summary}. {reason}".strip(),
        view_permission=perms.INVENTORY_PURCHASE,
        dedupe_key=f"assistant:{ctx.conversation_id}:{ctx.tool_use_id}",
        model_version=MODEL_VERSION,
        payload={"supplier_id": str(supplier.id), "lines": lines},
        evidence={"conversation_id": ctx.conversation_id, "requested_by": ctx.user.pk},
        source="assistant",
        actor=ctx.user,
    )
    if rec is None:
        raise ToolError("This draft already exists.")
    _draft_audit(ctx, rec, PO_KIND)
    return {
        "draft_id": str(rec.id),
        "status": "draft awaiting approval in Alerts; no order has been created",
        "supplier": supplier.name,
        "lines": len(lines),
    }


def _draft_shift_change(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    shift = None
    if args.get("shift_id"):
        try:
            shift = staff.get_shift(ctx.location, str(args["shift_id"]))
        except errors.NotFound:
            raise ToolError("No shift with that id.") from None
        payload["shift_id"] = str(shift.id)
    elif not args.get("role"):
        raise ToolError("A new shift needs a role.")
    starts = _aware(args.get("starts_at"), ctx, "starts_at") if args.get("starts_at") else None
    ends = _aware(args.get("ends_at"), ctx, "ends_at") if args.get("ends_at") else None
    if shift is None and (starts is None or ends is None):
        raise ToolError("A new shift needs starts_at and ends_at.")
    start_at = starts or (shift.starts_at if shift else None)
    end_at = ends or (shift.ends_at if shift else None)
    if start_at is None or end_at is None or end_at <= start_at:
        raise ToolError("A shift must end after it starts.")
    if end_at - start_at > timedelta(hours=16):
        raise ToolError("Shifts are at most 16 hours.")
    if starts:
        payload["starts_at"] = starts.isoformat()
    if ends:
        payload["ends_at"] = ends.isoformat()
    if args.get("role"):
        payload["role"] = str(args["role"])[:20]
    if "user_id" in args:
        user_id = args.get("user_id")
        if user_id is not None:
            roles = selectors.staff_roles(ctx.location)
            if not isinstance(user_id, int) or user_id not in roles:
                raise ToolError("No staff member with that user id at this location.")
        payload["user_id"] = user_id
    reason = str(args.get("reason", ""))[:300]
    what = "Move a shift" if shift else "Add a shift"
    rec = intelligence.recommend(
        location=ctx.location,
        domain="vanguard",
        kind=SHIFT_CHANGE_KIND,
        title=f"{what} (from ORION Assistant)",
        explanation=f"Drafted by the ORION Assistant at {ctx.user.full_name}'s request. "
        f"{reason}".strip(),
        view_permission=perms.STAFF_SCHEDULE,
        dedupe_key=f"assistant:{ctx.conversation_id}:{ctx.tool_use_id}",
        model_version=MODEL_VERSION,
        payload=payload,
        evidence={"conversation_id": ctx.conversation_id, "requested_by": ctx.user.pk},
        source="assistant",
        actor=ctx.user,
    )
    if rec is None:
        raise ToolError("This draft already exists.")
    _draft_audit(ctx, rec, SHIFT_CHANGE_KIND)
    return {
        "draft_id": str(rec.id),
        "status": "draft awaiting approval in Alerts; the schedule has not changed",
    }


CATALOGUE.add(
    Tool(
        "draft_purchase_order",
        "Draft a purchase order for a supplier. Creates a draft for a manager to review and "
        "approve in Alerts; it does not place or send an order.",
        perms.INVENTORY_PURCHASE,
        {
            "type": "object",
            "properties": {
                "supplier_id": {"type": "string"},
                "lines": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "ingredient_id": {"type": "string"},
                            "quantity": {
                                "type": "string",
                                "description": "Decimal quantity in the ingredient's base unit "
                                "or the purchase unit.",
                            },
                            "purchase_unit_id": {"type": "string"},
                        },
                        "required": ["ingredient_id", "quantity"],
                    },
                },
                "reason": {"type": "string"},
            },
            "required": ["supplier_id", "lines"],
        },
        _draft_purchase_order,
        drafts=True,
    )
)
CATALOGUE.add(
    Tool(
        "draft_shift_change",
        "Draft a schedule change: move an existing shift (shift_id plus new times, role or "
        "user_id) or add a new shift (role, starts_at, ends_at, optional user_id). Creates a "
        "draft for a manager to approve in Alerts; the schedule does not change until then.",
        perms.STAFF_SCHEDULE,
        {
            "type": "object",
            "properties": {
                "shift_id": {"type": "string"},
                "user_id": {"type": ["integer", "null"]},
                "role": {"type": "string"},
                "starts_at": {"type": "string", "description": "Local date-time, ISO 8601."},
                "ends_at": {"type": "string", "description": "Local date-time, ISO 8601."},
                "reason": {"type": "string"},
            },
        },
        _draft_shift_change,
        drafts=True,
    )
)
