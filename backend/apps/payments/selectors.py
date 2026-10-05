from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from django.db.models import QuerySet, Sum

from apps.core.lookups import get_or_404
from apps.core.money import percent_of
from apps.orders import selectors as orders
from apps.orders.pricing import allocate

from .models import (
    PAID_STATUSES,
    CashDrawer,
    DrawerMovement,
    DrawerSession,
    DrawerStatus,
    HouseAccount,
    HouseAccountEntry,
    HouseEntryKind,
    Payment,
    PaymentEntry,
    PaymentStatus,
)


def payments(location: Any) -> QuerySet[Payment]:
    return Payment.objects.filter(organization_id=location.organization_id, location=location)


def get_payment(location: Any, payment_id: UUID | str, *, lock: bool = False) -> Payment:
    qs = payments(location)
    if lock:
        qs = qs.select_for_update()
    return get_or_404(qs, payment_id)


def payments_for_check(location: Any, check_id: UUID) -> QuerySet[Payment]:
    return payments(location).filter(check_ref_id=check_id).order_by("created_at")


def payment_by_client_id(location: Any, client_id: UUID) -> Payment | None:
    """A payment of this location created under a client-chosen id (replayed requests)."""
    return payments(location).filter(pk=client_id).first()


def pending_amount(location: Any, check_id: UUID) -> int:
    total = (
        payments(location)
        .filter(check_ref_id=check_id, status=PaymentStatus.PENDING)
        .aggregate(s=Sum("amount"))["s"]
    )
    return int(total or 0)


def payment_by_intent(intent_id: str) -> Payment | None:
    """Webhook lookup: the intent ID is globally unique, so no tenant is known yet."""
    return Payment.objects.select_related("location").filter(provider_intent_id=intent_id).first()


def drawers(location: Any) -> QuerySet[CashDrawer]:
    return CashDrawer.objects.filter(location=location, is_active=True).order_by("name")


def get_drawer(location: Any, drawer_id: UUID | str) -> CashDrawer:
    return get_or_404(drawers(location), drawer_id)


def sessions(location: Any) -> QuerySet[DrawerSession]:
    return DrawerSession.objects.filter(
        organization_id=location.organization_id, location=location
    ).select_related("drawer", "opened_by", "closed_by")


def get_session(location: Any, session_id: UUID | str, *, lock: bool = False) -> DrawerSession:
    qs = sessions(location)
    if lock:
        qs = qs.select_for_update()
    return get_or_404(qs, session_id)


def open_sessions(location: Any) -> QuerySet[DrawerSession]:
    return sessions(location).filter(status=DrawerStatus.OPEN).order_by("opened_at")


def sessions_for_day(location: Any, day: date) -> QuerySet[DrawerSession]:
    return sessions(location).filter(business_day=day).order_by("opened_at")


def expected_cash(session: DrawerSession) -> int:
    total = DrawerMovement.objects.filter(session=session).aggregate(s=Sum("amount"))["s"]
    return int(total or 0)


def movements(session: DrawerSession) -> QuerySet[DrawerMovement]:
    return DrawerMovement.objects.filter(session=session).order_by("created_at")


# --- Splitting and tips (POS-04) ---------------------------------------------------------------


@dataclass(frozen=True)
class SplitPart:
    label: str
    amount: int
    seat: int | None = None


def split(
    location: Any,
    check_id: UUID | str,
    *,
    by: str,
    ways: int = 2,
    item_ids: list[UUID] | None = None,
) -> list[SplitPart]:
    """Suggested amounts for splitting what is still due. The parts always add up exactly."""
    check = orders.get_check_detail(location, check_id)
    due = max(check.balance_due - pending_amount(location, check.id), 0)
    items = [i for i in check.items.all() if i.status in ("unsent", "held", "sent")]
    if by == "even":
        return [
            SplitPart(label=f"{n + 1}/{ways}", amount=a)
            for n, a in enumerate(allocate(due, [1] * ways))
        ]
    if by == "items":
        wanted = {str(i) for i in (item_ids or [])}
        amount = sum(int(i.line_total) for i in items if str(i.id) in wanted)
        return [SplitPart(label="items", amount=min(amount, due))]
    # by seat: shared lines (seat 0) are spread evenly over the seats on the check
    seats = sorted({i.seat for i in items if i.seat})
    if not seats:
        return [SplitPart(label="all", amount=due)]
    per_seat = {s: sum(int(i.line_total) for i in items if i.seat == s) for s in seats}
    shared = sum(int(i.line_total) for i in items if not i.seat)
    for s, part in zip(seats, allocate(shared, [1] * len(seats)), strict=True):
        per_seat[s] += part
    # Scale to what is still due (earlier partial payments), keeping exact sums.
    full = sum(per_seat.values())
    parts = allocate(due, [per_seat[s] for s in seats]) if full != due else list(per_seat.values())
    return [
        SplitPart(label=f"Seat {s}", amount=a, seat=s) for s, a in zip(seats, parts, strict=True)
    ]


@dataclass(frozen=True)
class TipOption:
    percent_bp: int
    amount: int


def tip_options(location: Any, check: Any) -> list[TipOption]:
    """Tip presets on the pre-tax, post-discount amount."""
    presets = orders.order_settings(location).tip_presets_bp or [1800, 2000, 2200]
    base = int(check.subtotal) - int(check.discount_total)
    return [TipOption(percent_bp=bp, amount=percent_of(max(base, 0), bp)) for bp in presets]


def paid_payments(location: Any, check_id: UUID) -> QuerySet[Payment]:
    return payments_for_check(location, check_id).filter(status__in=PAID_STATUSES)


# --- Reporting reads (FIN-01) --------------------------------------------------------------------


def ledger_for_checks(location: Any, check_ids: list[UUID]) -> QuerySet[PaymentEntry]:
    """Charge and refund entries for these checks, whatever day they were recorded."""
    return PaymentEntry.objects.filter(
        organization_id=location.organization_id, location=location, check_ref_id__in=check_ids
    )


def ledger_between(location: Any, start: date, end: date) -> QuerySet[PaymentEntry]:
    """Entries recorded on business days in [start, end) (tip pooling)."""
    return PaymentEntry.objects.filter(
        organization_id=location.organization_id,
        location=location,
        business_day__gte=start,
        business_day__lt=end,
    )


def refund_entries_between(location: Any, start: date, end: date) -> QuerySet[PaymentEntry]:
    """Refund ledger entries recorded on business days in [start, end), with their check."""
    return ledger_between(location, start, end).filter(kind="refund").select_related("check_ref")


def closed_sessions_between(location: Any, start: date, end: date) -> QuerySet[DrawerSession]:
    return (
        sessions(location)
        .filter(status=DrawerStatus.CLOSED, business_day__gte=start, business_day__lt=end)
        .select_related("drawer", "opened_by", "closed_by")
    )


# --- House accounts (POS-04 [R2]) ----------------------------------------------------------------


def house_accounts(org: Any, *, active_only: bool = False) -> QuerySet[HouseAccount]:
    qs = HouseAccount.objects.filter(organization=org)
    if active_only:
        qs = qs.filter(is_active=True)
    return qs.order_by("name")


def get_house_account(org: Any, account_id: UUID | str, *, lock: bool = False) -> HouseAccount:
    qs = house_accounts(org)
    if lock:
        qs = qs.select_for_update()
    return get_or_404(qs, account_id)


def house_entries(account: HouseAccount) -> QuerySet[HouseAccountEntry]:
    return HouseAccountEntry.objects.filter(
        organization_id=account.organization_id, account=account
    ).order_by("created_at", "id")


def house_balance_from_ledger(account: HouseAccount) -> int:
    """What the account owes, rebuilt purely from its ledger (must equal ``account.balance``)."""
    return int(house_entries(account).aggregate(t=Sum("amount"))["t"] or 0)


@dataclass
class HouseStatement:
    account: HouseAccount
    start: date
    end: date
    opening_balance: int
    charges: int
    refunds: int
    payments: int
    closing_balance: int
    entries: list[HouseAccountEntry]


def house_statement(account: HouseAccount, start: date, end: date) -> HouseStatement:
    """Entries on business days in [start, end] with the balance before and after."""
    ledger = house_entries(account)
    opening = int(ledger.filter(business_day__lt=start).aggregate(t=Sum("amount"))["t"] or 0)
    entries = list(
        ledger.filter(business_day__gte=start, business_day__lte=end).select_related(
            "location", "payment__check_ref"
        )
    )
    totals = dict.fromkeys(HouseEntryKind.values, 0)
    for e in entries:
        totals[e.kind] += int(e.amount)
    return HouseStatement(
        account=account,
        start=start,
        end=end,
        opening_balance=opening,
        charges=totals[HouseEntryKind.CHARGE],
        refunds=-totals[HouseEntryKind.REFUND],
        payments=-totals[HouseEntryKind.PAYMENT],
        closing_balance=opening + sum(totals.values()),
        entries=entries,
    )
