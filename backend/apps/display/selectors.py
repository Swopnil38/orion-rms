"""What the customer display shows (POS-11). Everything here is safe for a customer to see:
no staff names, notes, allergies or other guests' data."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from django.utils import timezone

from apps.core import errors
from apps.engagement import selectors as engagement
from apps.guests import selectors as guests
from apps.orders import selectors as orders

from .models import CustomerDisplay

THANKS_FOR = timedelta(seconds=20)

# Check statuses (orders.CheckStatus); another app's models are not imported.
CLOSED = "closed"
VOIDED = "voided"

IDLE = "idle"
ORDER = "order"
THANKS = "thanks"


@dataclass(frozen=True)
class DisplayLine:
    id: Any
    name: str
    quantity: int
    modifiers: list[str]
    line_total: int


@dataclass(frozen=True)
class DisplayLoyalty:
    """The guest on the check: points earned this visit and their balance."""

    first_name: str
    points_earned: int
    balance: int
    tier: str


@dataclass(frozen=True)
class DisplayView:
    state: str
    server_time: datetime
    check_id: Any = None
    number: int | None = None
    mode: str = ""
    lines: list[DisplayLine] = field(default_factory=list)
    subtotal: int = 0
    discount_total: int = 0
    service_charge_total: int = 0
    tax_total: int = 0
    total: int = 0
    paid_total: int = 0
    balance_due: int = 0
    thanks_until: datetime | None = None
    loyalty: DisplayLoyalty | None = None
    loyalty_invite: bool = False
    version: int = 0


def get_display(location: Any) -> CustomerDisplay | None:
    return CustomerDisplay.objects.filter(
        organization_id=location.organization_id, location=location
    ).first()


def _lines(check: Any) -> list[DisplayLine]:
    out: list[DisplayLine] = []
    for item in orders.active_items(check).order_by("created_at"):
        mods = [("  " if m.get("parent") else "") + str(m["name"]) for m in item.modifiers]
        out.append(
            DisplayLine(
                id=item.id,
                name=item.name,
                quantity=item.quantity,
                modifiers=mods,
                line_total=int(item.line_total),
            )
        )
    return out


def _loyalty(check: Any, location: Any) -> tuple[DisplayLoyalty | None, bool]:
    """The loyalty prompt after payment: this guest's points, or an invitation to join."""
    org = location.organization
    if check.guest_id is None:
        return None, True
    try:
        guest = guests.get_guest(org, check.guest_id)
    except errors.NotFound:
        return None, True
    account = engagement.account_for(org, check.guest_id)
    if account is None or account.closed_at is not None:
        return None, True
    return (
        DisplayLoyalty(
            first_name=(guest.first_name or "").strip(),
            points_earned=max(engagement.check_points(account, check.id), 0),
            balance=int(account.balance),
            tier=account.tier or "",
        ),
        False,
    )


def current_view(location: Any, *, now: datetime | None = None) -> DisplayView:
    """The display's state: idle, the live check, or thanks for a few seconds after payment."""
    now = now or timezone.now()
    row = get_display(location)
    if row is None or row.check_ref_id is None:
        return DisplayView(state=IDLE, server_time=now)
    check = orders.get_check_detail(location, row.check_ref_id)
    if check.status == VOIDED:
        return DisplayView(state=IDLE, server_time=now)
    base: dict[str, Any] = {
        "server_time": now,
        "check_id": check.id,
        "number": check.number,
        "mode": check.mode,
        "version": check.version,
        "subtotal": int(check.subtotal),
        "discount_total": int(check.discount_total),
        "service_charge_total": int(check.service_charge_total),
        "tax_total": int(check.tax_total),
        "total": int(check.total),
        "paid_total": int(check.paid_total),
        "balance_due": check.balance_due,
    }
    if check.status == CLOSED:
        until = (check.closed_at or row.presented_at) + THANKS_FOR
        if now >= until:
            return DisplayView(state=IDLE, server_time=now)
        loyalty, invite = _loyalty(check, location)
        return DisplayView(
            state=THANKS,
            lines=_lines(check),
            thanks_until=until,
            loyalty=loyalty,
            loyalty_invite=invite,
            **base,
        )
    lines = _lines(check)
    if not lines:
        return DisplayView(state=IDLE, server_time=now)
    return DisplayView(state=ORDER, lines=lines, **base)
