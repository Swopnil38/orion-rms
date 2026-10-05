"""Payments, refunds, cash drawers and house accounts (POS-04, POS-07, POS-08).

Card payments are three steps so no database transaction is held open across a network call:
record a pending payment (reserving that part of the balance), call the gateway with the payment
ID as idempotency key, then apply the result. A Stripe webhook can deliver the same result later;
applying it twice is a no-op.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts import permissions as perms
from apps.accounts import services as accounts
from apps.audit import services as audit
from apps.core import errors, realtime
from apps.core.events import publish
from apps.core.ids import uuid7
from apps.core.time import business_day
from apps.integrations import registry
from apps.integrations.stripe_gateway import Intent
from apps.notifications import services as notifications
from apps.orders import selectors as orders_selectors
from apps.orders import services as orders

from . import selectors
from .events import PaymentFailed, PaymentRefunded, PaymentSucceeded
from .models import (
    PAID_STATUSES,
    CashDrawer,
    DrawerMovement,
    DrawerMovementKind,
    DrawerSession,
    DrawerStatus,
    EntryKind,
    HouseAccount,
    HouseAccountEntry,
    HouseEntryKind,
    Payment,
    PaymentEntry,
    PaymentStatus,
    Refund,
    RefundStatus,
    SettlementMethod,
    Tender,
)

logger = logging.getLogger(__name__)


def _actor(actor: Any) -> Any:
    return actor if getattr(actor, "pk", None) else None


def _money(value: Any, name: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be integer minor units")
    if value < minimum:
        raise errors.ValidationError(fields={name: [f"Must be at least {minimum}."]})
    return value


def _broadcast(payment: Payment) -> None:
    realtime.broadcast(
        payment.location_id,
        "pos",
        "payment.result",
        {
            "payment_id": str(payment.id),
            "check_id": str(payment.check_ref_id),
            "status": payment.status,
        },
    )


def _reserve(location: Any, check_id: UUID | str, amount: int) -> Any:
    """Lock the check and make sure ``amount`` fits in what is due and not already pending."""
    check = orders_selectors.get_check(location, check_id, lock=True)
    if check.status != "open":
        raise errors.InvalidTransition("This check is closed.", code="check_closed")
    available = check.balance_due - selectors.pending_amount(location, check.id)
    if amount > available:
        raise errors.BusinessRuleViolation(
            "That is more than the balance due.",
            code="overpayment",
            fields={"balance_due": [str(max(available, 0))]},
        )
    return check


def _replayed(location: Any, client_id: UUID | None) -> Payment | None:
    if client_id is None:
        return None
    existing = Payment.objects.filter(pk=client_id).first()
    if existing is not None and existing.location_id != location.id:
        raise errors.Conflict("That id is already used.", code="id_conflict")
    return existing


def _succeed(payment: Payment, *, actor: Any = None) -> Payment:
    """Mark a locked pending payment succeeded and record it everywhere. Call inside atomic."""
    payment.status = PaymentStatus.SUCCEEDED
    payment.succeeded_at = timezone.now()
    payment.save()
    check = orders_selectors.get_check(payment.location, payment.check_ref_id)
    orders.apply_payment(
        check=check,
        amount=int(payment.amount),
        tip=int(payment.tip),
        confirmed_by_gateway=payment.tender == Tender.CARD,
    )
    PaymentEntry.objects.create(
        organization_id=payment.organization_id,
        location_id=payment.location_id,
        payment=payment,
        check_ref_id=payment.check_ref_id,
        kind=EntryKind.CHARGE,
        tender=payment.tender,
        amount=payment.amount,
        tip=payment.tip,
        business_day=payment.business_day,
        staff=payment.created_by,
        dedupe_key=f"charge:{payment.id}",
    )
    publish(
        PaymentSucceeded(
            organization_id=payment.organization_id,
            location_id=payment.location_id,
            check_id=payment.check_ref_id,
            payment_id=payment.id,
            tender=payment.tender,
            amount=int(payment.amount),
            tip=int(payment.tip),
        )
    )
    _broadcast(payment)
    return payment


def _fail(
    payment: Payment, code: str, message: str, *, status: str = PaymentStatus.FAILED
) -> Payment:
    payment.status = status
    payment.failure_code = code[:64]
    payment.failure_message = message[:200]
    payment.save()
    publish(
        PaymentFailed(
            organization_id=payment.organization_id,
            location_id=payment.location_id,
            check_id=payment.check_ref_id,
            payment_id=payment.id,
            failure_code=payment.failure_code,
        )
    )
    _broadcast(payment)
    return payment


# --- Card (Stripe Terminal) --------------------------------------------------------------------


def start_card_payment(
    *,
    location: Any,
    check_id: UUID | str,
    amount: int,
    actor: Any,
    reader_id: str,
    tip: int = 0,
    seat: int | None = None,
    client_id: UUID | None = None,
) -> Payment:
    """Charge a card on a reader. Returns the payment: succeeded, failed or still pending."""
    _money(amount, "amount", minimum=1)
    _money(tip, "tip")
    with transaction.atomic():
        existing = _replayed(location, client_id)
        if existing is not None:
            return existing
        check = _reserve(location, check_id, amount)
        kwargs: dict[str, Any] = {"pk": client_id} if client_id else {}
        payment = Payment.objects.create(
            **kwargs,
            organization_id=location.organization_id,
            location=location,
            check_ref=check,
            tender=Tender.CARD,
            amount=amount,
            tip=tip,
            seat=seat,
            reader_id=reader_id[:64],
            business_day=business_day(location, timezone.now()),
            created_by=_actor(actor),
        )
    gateway = registry.payments()
    try:
        intent = gateway.create_intent(
            amount=amount + tip,
            currency=location.currency,
            idempotency_key=str(payment.id),
            metadata={
                "payment_id": str(payment.id),
                "check_id": str(check.id),
                "location_id": str(location.id),
            },
        )
        with transaction.atomic():
            Payment.objects.filter(pk=payment.pk).update(provider_intent_id=intent.id)
        intent = gateway.process_on_reader(intent_id=intent.id, reader_id=reader_id)
    except Exception:
        logger.exception("card gateway call failed", extra={"payment_id": str(payment.id)})
        return apply_intent(
            payment_id=payment.id,
            intent=Intent(
                id="",
                status="requires_payment_method",
                failure_code="gateway_unavailable",
                failure_message="The card reader could not be reached. Try again.",
            ),
        )
    return apply_intent(payment_id=payment.id, intent=intent)


@transaction.atomic
def apply_intent(*, payment_id: UUID, intent: Intent) -> Payment:
    """Apply a gateway result to a payment. Repeats (webhook after sync result) are no-ops."""
    payment = Payment.objects.select_for_update().select_related("location").get(pk=payment_id)
    if payment.status != PaymentStatus.PENDING:
        return payment
    if intent.id and not payment.provider_intent_id:
        payment.provider_intent_id = intent.id
    if intent.card_brand:
        payment.card_brand = intent.card_brand[:16]
        payment.card_last4 = intent.card_last4[:4]
    if intent.status == "succeeded":
        return _succeed(payment)
    if intent.status in ("requires_payment_method", "canceled"):
        return _fail(
            payment,
            intent.failure_code or "card_declined",
            intent.failure_message or "The card was declined.",
            status=PaymentStatus.CANCELED if intent.status == "canceled" else PaymentStatus.FAILED,
        )
    payment.save()
    return payment  # processing: the webhook finishes it


def cancel_payment(*, payment: Payment, actor: Any = None) -> Payment:
    if payment.status != PaymentStatus.PENDING:
        raise errors.InvalidTransition("Only pending payments can be canceled.", code="not_pending")
    if payment.provider_intent_id:
        intent = registry.payments().cancel_intent(intent_id=payment.provider_intent_id)
    else:
        intent = Intent(id="", status="canceled")
    return apply_intent(payment_id=payment.id, intent=intent)


# --- Card, online (Stripe Payment Element: QR pay at table, FOH-06) ------------------------------

ONLINE_CHANNEL = "online"  # Payment.reader_id of payments made from a guest's own device
ONLINE_PAYMENT_TTL_MINUTES = 20


def start_online_card_payment(
    *,
    location: Any,
    check_id: UUID | str,
    amount: int,
    tip: int = 0,
    client_id: UUID | None = None,
) -> tuple[Payment, str]:
    """Reserve ``amount`` of the check and open a Payment Element intent for the guest.

    Returns the pending payment and the intent's client secret (empty when the gateway failed or
    the payment is no longer pending). Replaying ``client_id`` returns the same payment.
    """
    _money(amount, "amount", minimum=1)
    _money(tip, "tip")
    with transaction.atomic():
        existing = _replayed(location, client_id)
        if existing is None:
            check = _reserve(location, check_id, amount)
            kwargs: dict[str, Any] = {"pk": client_id} if client_id else {}
            payment = Payment.objects.create(
                **kwargs,
                organization_id=location.organization_id,
                location=location,
                check_ref=check,
                tender=Tender.CARD,
                amount=amount,
                tip=tip,
                reader_id=ONLINE_CHANNEL,
                business_day=business_day(location, timezone.now()),
            )
        else:
            payment = existing
            if str(payment.check_ref_id) != str(check_id):
                raise errors.Conflict("That id is already used.", code="id_conflict")
    if payment.status != PaymentStatus.PENDING:
        return payment, ""
    try:
        intent = registry.payments().create_online_intent(
            amount=int(payment.amount) + int(payment.tip),
            currency=location.currency,
            idempotency_key=str(payment.id),
            metadata={
                "payment_id": str(payment.id),
                "check_id": str(payment.check_ref_id),
                "location_id": str(location.id),
            },
        )
    except Exception:
        logger.exception("online intent failed", extra={"payment_id": str(payment.id)})
        failed = apply_intent(
            payment_id=payment.id,
            intent=Intent(
                id="",
                status="requires_payment_method",
                failure_code="gateway_unavailable",
                failure_message="Card payments are unavailable right now. Ask your server.",
            ),
        )
        return failed, ""
    if not payment.provider_intent_id:
        with transaction.atomic():
            Payment.objects.filter(pk=payment.pk).update(provider_intent_id=intent.id)
        payment.provider_intent_id = intent.id
    return payment, intent.client_secret


def confirm_online_payment(*, location: Any, payment_id: UUID | str) -> Payment:
    """After the guest's Payment Element confirms, ask the gateway what happened and apply it.

    A payment the guest has not completed stays pending; a decline is retryable on the same
    intent, so it is not final here (expiry or the webhook settle abandoned ones).
    """
    payment = selectors.get_payment(location, payment_id)
    if payment.status != PaymentStatus.PENDING or not payment.provider_intent_id:
        return payment
    try:
        intent = registry.payments().retrieve_intent(intent_id=payment.provider_intent_id)
    except Exception:
        logger.exception("intent lookup failed", extra={"payment_id": str(payment.id)})
        raise errors.BusinessRuleViolation(
            "We could not confirm your payment yet. Try again in a moment.",
            code="gateway_unavailable",
        ) from None
    if intent.status == "succeeded":
        return apply_intent(payment_id=payment.id, intent=intent)
    if intent.status == "canceled":
        return apply_intent(payment_id=payment.id, intent=intent)
    return payment  # not finished (or declined and retryable): still pending


def expire_stale_online_payments(*, now: datetime | None = None) -> int:
    """Release the balance held by guest payments nobody finished (beat task)."""
    now = now or timezone.now()
    cutoff = now - timedelta(minutes=ONLINE_PAYMENT_TTL_MINUTES)
    stale = Payment.objects.filter(
        reader_id=ONLINE_CHANNEL, status=PaymentStatus.PENDING, created_at__lt=cutoff
    ).select_related("location")
    expired = 0
    for payment in stale:
        gateway = registry.payments()
        try:
            if payment.provider_intent_id:
                latest = gateway.retrieve_intent(intent_id=payment.provider_intent_id)
                if latest.status == "succeeded":
                    apply_intent(payment_id=payment.id, intent=latest)
                    continue
                gateway.cancel_intent(intent_id=payment.provider_intent_id)
        except Exception:
            logger.exception(
                "could not expire online payment", extra={"payment_id": str(payment.id)}
            )
            continue
        apply_intent(payment_id=payment.id, intent=Intent(id="", status="canceled"))
        expired += 1
    return expired


def terminal_connection_token(*, location: Any) -> str:
    return registry.payments().connection_token(location_ref=str(location.id))


def record_stripe_event(event: dict[str, Any]) -> Payment | None:
    """Process a verified Stripe event (Architecture §7.3)."""
    kind = event.get("type", "")
    obj = (event.get("data") or {}).get("object") or {}
    if kind not in (
        "payment_intent.succeeded",
        "payment_intent.payment_failed",
        "payment_intent.canceled",
    ):
        return None
    payment = selectors.payment_by_intent(str(obj.get("id", "")))
    if payment is None:
        logger.warning("stripe event for unknown intent", extra={"event_id": event.get("id")})
        return None
    if kind == "payment_intent.payment_failed" and payment.reader_id == ONLINE_CHANNEL:
        return payment  # a declined card on a Payment Element intent can be retried: not final
    charge = obj.get("latest_charge") if isinstance(obj.get("latest_charge"), dict) else {}
    card = ((charge or {}).get("payment_method_details") or {}).get("card_present") or {}
    error = obj.get("last_payment_error") or {}
    status = {
        "payment_intent.succeeded": "succeeded",
        "payment_intent.payment_failed": "requires_payment_method",
        "payment_intent.canceled": "canceled",
    }[kind]
    return apply_intent(
        payment_id=payment.id,
        intent=Intent(
            id=str(obj["id"]),
            status=status,
            card_brand=str(card.get("brand", "")),
            card_last4=str(card.get("last4", "")),
            failure_code=str(error.get("decline_code") or error.get("code") or ""),
            failure_message=str(error.get("message", "")),
        ),
    )


# --- Cash --------------------------------------------------------------------------------------


def _session_for(location: Any, drawer_id: UUID | None) -> DrawerSession:
    open_ = selectors.open_sessions(location).select_for_update(of=("self",))
    if drawer_id is not None:
        open_ = open_.filter(drawer_id=drawer_id)
    found = list(open_[:2])
    if not found:
        raise errors.BusinessRuleViolation("Open a cash drawer first.", code="no_open_drawer")
    if len(found) > 1:
        raise errors.ValidationError(
            "Pick which drawer.", code="drawer_required", fields={"drawer_id": ["Required."]}
        )
    return found[0]


@transaction.atomic
def pay_cash(
    *,
    location: Any,
    check_id: UUID | str,
    amount: int,
    tendered: int,
    actor: Any,
    tip: int = 0,
    seat: int | None = None,
    drawer_id: UUID | None = None,
    client_id: UUID | None = None,
) -> Payment:
    """Take cash, with change computed by the server. Works for offline replays via client_id."""
    _money(amount, "amount", minimum=1)
    _money(tip, "tip")
    _money(tendered, "tendered")
    existing = _replayed(location, client_id)
    if existing is not None:
        return existing
    if tendered < amount + tip:
        raise errors.ValidationError(
            "Not enough cash for the amount and tip.", fields={"tendered": ["Too little."]}
        )
    check = _reserve(location, check_id, amount)
    session = _session_for(location, drawer_id)
    kwargs: dict[str, Any] = {"pk": client_id} if client_id else {}
    payment = Payment.objects.create(
        **kwargs,
        organization_id=location.organization_id,
        location=location,
        check_ref=check,
        tender=Tender.CASH,
        amount=amount,
        tip=tip,
        seat=seat,
        cash_tendered=tendered,
        change_given=tendered - amount - tip,
        drawer_session=session,
        business_day=business_day(location, timezone.now()),
        created_by=_actor(actor),
    )
    DrawerMovement.objects.create(
        organization_id=location.organization_id,
        location=location,
        session=session,
        kind=DrawerMovementKind.SALE,
        amount=amount + tip,
        payment=payment,
        actor=_actor(actor),
        dedupe_key=f"sale:{payment.id}",
    )
    return _succeed(payment, actor=actor)


# --- Refunds -----------------------------------------------------------------------------------


def refund(
    *,
    payment: Payment,
    amount: int,
    reason: str,
    actor: Any,
    tip_amount: int = 0,
    approval_token: str | None = None,
    drawer_id: UUID | None = None,
) -> Refund:
    """Full or partial refund with manager approval (POS-04). Audited."""
    _money(amount, "amount")
    _money(tip_amount, "tip_amount")
    if amount + tip_amount <= 0:
        raise errors.ValidationError(fields={"amount": ["Enter an amount to refund."]})
    if not reason.strip():
        raise errors.ValidationError(fields={"reason": ["A reason is required."]})
    location = payment.location
    with transaction.atomic():
        locked = Payment.objects.select_for_update().get(pk=payment.pk)
        if locked.status not in PAID_STATUSES:
            raise errors.InvalidTransition("Only paid payments can be refunded.", code="not_paid")
        if amount > locked.amount - locked.refunded_amount or tip_amount > (
            locked.tip - locked.refunded_tip
        ):
            raise errors.BusinessRuleViolation(
                "That is more than is left to refund.", code="over_refund"
            )
        approver = accounts.authorize(
            location=location,
            actor=actor,
            action=perms.PAYMENTS_REFUND,
            approval_token=approval_token,
        )
        session = _session_for(location, drawer_id) if locked.tender == Tender.CASH else None
        pending = Refund.objects.create(
            organization_id=location.organization_id,
            location=location,
            payment=locked,
            amount=amount,
            tip_amount=tip_amount,
            reason=reason[:80],
            approved_by=approver,
            drawer_session=session,
            created_by=_actor(actor),
        )
    if locked.tender == Tender.CARD:
        try:
            result = registry.payments().refund(
                intent_id=locked.provider_intent_id or "",
                amount=amount + tip_amount,
                idempotency_key=f"refund-{pending.id}",
            )
        except Exception:
            logger.exception("refund gateway call failed", extra={"refund_id": str(pending.id)})
            Refund.objects.filter(pk=pending.pk).update(status=RefundStatus.FAILED)
            raise errors.Conflict(
                "The card refund could not be sent. Try again.", code="gateway_unavailable"
            ) from None
        if result.status == "failed":
            Refund.objects.filter(pk=pending.pk).update(status=RefundStatus.FAILED)
            raise errors.BusinessRuleViolation("The card refund was refused.", code="refund_failed")
        provider_id = result.id
    else:
        provider_id = ""
    return _complete_refund(pending.id, provider_id=provider_id, actor=actor)


@transaction.atomic
def _complete_refund(refund_id: UUID, *, provider_id: str, actor: Any) -> Refund:
    done = Refund.objects.select_for_update().select_related("payment").get(pk=refund_id)
    if done.status == RefundStatus.SUCCEEDED:
        return done
    payment = Payment.objects.select_for_update().get(pk=done.payment_id)
    done.status = RefundStatus.SUCCEEDED
    done.provider_refund_id = provider_id
    done.save()
    payment.refunded_amount = int(payment.refunded_amount) + int(done.amount)
    payment.refunded_tip = int(payment.refunded_tip) + int(done.tip_amount)
    fully = payment.refunded_amount == payment.amount and payment.refunded_tip == payment.tip
    payment.status = PaymentStatus.REFUNDED if fully else PaymentStatus.PARTIALLY_REFUNDED
    payment.save()
    location = payment.location
    check = orders_selectors.get_check(location, payment.check_ref_id)
    orders.apply_payment(check=check, amount=-int(done.amount), tip=-int(done.tip_amount))
    day = business_day(location, timezone.now())
    PaymentEntry.objects.create(
        organization_id=payment.organization_id,
        location_id=payment.location_id,
        payment=payment,
        refund=done,
        check_ref_id=payment.check_ref_id,
        kind=EntryKind.REFUND,
        tender=payment.tender,
        amount=-int(done.amount),
        tip=-int(done.tip_amount),
        business_day=day,
        staff=_actor(actor),
        dedupe_key=f"refund:{done.id}",
    )
    if payment.tender == Tender.HOUSE and payment.house_account_id:
        _post_house_entry(
            account=HouseAccount.objects.select_for_update().get(pk=payment.house_account_id),
            location=location,
            kind=HouseEntryKind.REFUND,
            amount=-(int(done.amount) + int(done.tip_amount)),
            business_day=day,
            dedupe_key=f"refund:{done.id}",
            actor=actor,
            payment=payment,
            refund=done,
        )
    if done.drawer_session_id:
        DrawerMovement.objects.create(
            organization_id=payment.organization_id,
            location_id=payment.location_id,
            session_id=done.drawer_session_id,
            kind=DrawerMovementKind.REFUND,
            amount=-(int(done.amount) + int(done.tip_amount)),
            payment=payment,
            reason=done.reason,
            actor=_actor(actor),
            dedupe_key=f"refund:{done.id}",
        )
    audit.record(
        organization_id=payment.organization_id,
        location_id=payment.location_id,
        actor_id=getattr(actor, "pk", None),
        action="payments.refunded",
        object_type="payment",
        object_id=str(payment.id),
        before={
            "status": PaymentStatus.SUCCEEDED,
            "refunded": int(payment.refunded_amount) - int(done.amount),
        },
        after={
            "status": payment.status,
            "refunded": int(payment.refunded_amount),
            "amount": int(done.amount),
            "tip_amount": int(done.tip_amount),
            "approved_by": done.approved_by_id,
        },
        reason=done.reason,
    )
    publish(
        PaymentRefunded(
            organization_id=payment.organization_id,
            location_id=payment.location_id,
            check_id=payment.check_ref_id,
            payment_id=payment.id,
            refund_id=done.id,
            amount=int(done.amount),
        )
    )
    _broadcast(payment)
    return done


# --- House accounts (POS-04 [R2]) ---------------------------------------------------------------

HOUSE_ACCOUNT_FIELDS = (
    "name",
    "contact_name",
    "email",
    "phone",
    "credit_limit",
    "is_active",
    "notes",
)


def _house_audit_view(account: HouseAccount) -> dict[str, Any]:
    """What the audit log keeps about an account (no contact details: PII stays out of logs)."""
    return {
        "name": account.name,
        "credit_limit": int(account.credit_limit),
        "is_active": account.is_active,
    }


@transaction.atomic
def save_house_account(
    *, organization: Any, data: dict[str, Any], actor: Any, account: HouseAccount | None = None
) -> HouseAccount:
    """Create or edit a house account. Audited. Lowering the limit below the balance only blocks
    new charges; it never changes what is owed."""
    if account is not None:
        account = HouseAccount.objects.select_for_update().get(pk=account.pk)
    before = _house_audit_view(account) if account is not None else None
    target = account or HouseAccount(organization=organization, created_by=_actor(actor))
    for key in HOUSE_ACCOUNT_FIELDS:
        if key in data:
            setattr(target, key, data[key])
    target.name = str(target.name or "").strip()[:120]
    if not target.name:
        raise errors.ValidationError(fields={"name": ["Give the account a name."]})
    _money(target.credit_limit, "credit_limit")
    duplicate = HouseAccount.objects.filter(organization=organization, name__iexact=target.name)
    if account is not None:
        duplicate = duplicate.exclude(pk=account.pk)
    if duplicate.exists():
        raise errors.ValidationError(fields={"name": ["Another account already has this name."]})
    try:
        with transaction.atomic():
            target.save()
    except IntegrityError:
        raise errors.ValidationError(
            fields={"name": ["Another account already has this name."]}
        ) from None
    audit.record(
        organization_id=organization.id,
        actor_id=getattr(actor, "pk", None),
        action="payments.house_account_updated" if before else "payments.house_account_created",
        object_type="house_account",
        object_id=str(target.id),
        before=before,
        after=_house_audit_view(target),
    )
    return target


def _post_house_entry(
    *,
    account: HouseAccount,
    location: Any,
    kind: str,
    amount: int,
    business_day: Any,
    dedupe_key: str,
    actor: Any,
    payment: Payment | None = None,
    refund: Refund | None = None,
    method: str = "",
    reference: str = "",
    entry_id: UUID | None = None,
) -> HouseAccountEntry:
    """Append one ledger row and move the cached balance. ``account`` must be locked."""
    entry = HouseAccountEntry.objects.create(
        id=entry_id or uuid7(),
        organization_id=account.organization_id,
        account=account,
        location=location,
        kind=kind,
        amount=amount,
        payment=payment,
        refund=refund,
        method=method,
        reference=reference[:80],
        business_day=business_day,
        dedupe_key=dedupe_key,
        created_by=_actor(actor),
    )
    account.balance = int(account.balance) + amount
    account.save(update_fields=["balance", "updated_at"])
    return entry


def charge_house_account(
    *,
    location: Any,
    check_id: UUID | str,
    account_id: UUID | str,
    amount: int,
    actor: Any,
    tip: int = 0,
    seat: int | None = None,
    approval_token: str | None = None,
    client_id: UUID | None = None,
) -> Payment:
    """Charge (part of) a check to a house account (POS-04 [R2]).

    Needs ``payments.house_charge`` or a manager's single-use approval token. The credit limit
    (balance + amount + tip <= limit) is enforced with the account row locked, so concurrent
    charges cannot overshoot it. Audited. A replay with the same ``client_id`` returns the
    original payment.
    """
    _money(amount, "amount", minimum=1)
    _money(tip, "tip")
    with transaction.atomic():
        existing = _replayed(location, client_id)
        if existing is not None:
            return existing
        approver = accounts.authorize(
            location=location,
            actor=actor,
            action=perms.PAYMENTS_HOUSE_CHARGE,
            approval_token=approval_token,
        )
        check = _reserve(location, check_id, amount)
        account = selectors.get_house_account(location.organization, account_id, lock=True)
        if not account.is_active:
            raise errors.BusinessRuleViolation(
                "This house account is closed.", code="house_account_inactive"
            )
        charge = amount + tip
        available = int(account.credit_limit) - int(account.balance)
        if charge > available:
            raise errors.BusinessRuleViolation(
                "This would go over the account's credit limit.",
                code="credit_limit_exceeded",
                fields={"available_credit": [str(max(available, 0))]},
            )
        day = business_day(location, timezone.now())
        kwargs: dict[str, Any] = {"pk": client_id} if client_id else {}
        payment = Payment.objects.create(
            **kwargs,
            organization_id=location.organization_id,
            location=location,
            check_ref=check,
            tender=Tender.HOUSE,
            amount=amount,
            tip=tip,
            seat=seat,
            house_account=account,
            external_label=account.name[:40],
            business_day=day,
            created_by=_actor(actor),
        )
        _post_house_entry(
            account=account,
            location=location,
            kind=HouseEntryKind.CHARGE,
            amount=charge,
            business_day=day,
            dedupe_key=f"charge:{payment.id}",
            actor=actor,
            payment=payment,
        )
        audit.record(
            organization_id=location.organization_id,
            location_id=location.id,
            actor_id=getattr(actor, "pk", None),
            action="payments.house_charged",
            object_type="house_account",
            object_id=str(account.id),
            before={"balance": int(account.balance) - charge},
            after={
                "balance": int(account.balance),
                "payment_id": str(payment.id),
                "check_id": str(check.id),
                "amount": amount,
                "tip": tip,
                "approved_by": approver.pk,
            },
        )
        return _succeed(payment, actor=actor)


@transaction.atomic
def record_house_payment(
    *,
    location: Any,
    account_id: UUID | str,
    amount: int,
    method: str,
    actor: Any,
    reference: str = "",
    client_id: UUID | None = None,
) -> HouseAccountEntry:
    """The customer pays (part of) what they owe; the balance cannot go below zero. Audited.

    Settlements are not sales: they never touch checks, the payment ledger or a cash drawer
    (cash taken at the counter goes into a drawer with a pay-in).
    """
    _money(amount, "amount", minimum=1)
    if method not in SettlementMethod.values:
        raise errors.ValidationError(fields={"method": ["Unknown payment method."]})
    if client_id is not None:
        existing = HouseAccountEntry.objects.filter(pk=client_id).first()
        if existing is not None:
            if (
                str(existing.account_id) != str(account_id)
                or existing.organization_id != location.organization_id
            ):
                raise errors.Conflict("That id is already used.", code="id_conflict")
            return existing
    account = selectors.get_house_account(location.organization, account_id, lock=True)
    if amount > int(account.balance):
        raise errors.BusinessRuleViolation(
            "That is more than the account owes.",
            code="overpayment",
            fields={"balance": [str(max(int(account.balance), 0))]},
        )
    entry_id = client_id or uuid7()
    entry = _post_house_entry(
        account=account,
        location=location,
        kind=HouseEntryKind.PAYMENT,
        amount=-amount,
        business_day=business_day(location, timezone.now()),
        dedupe_key=f"payment:{entry_id}",
        actor=actor,
        method=method,
        reference=reference,
        entry_id=entry_id,
    )
    audit.record(
        organization_id=location.organization_id,
        location_id=location.id,
        actor_id=getattr(actor, "pk", None),
        action="payments.house_payment_received",
        object_type="house_account",
        object_id=str(account.id),
        before={"balance": int(account.balance) + amount},
        after={"balance": int(account.balance), "amount": amount, "method": method},
    )
    return entry


# --- Cash drawers (POS-08)---------------------------------------------------------------------


@transaction.atomic
def save_drawer(*, location: Any, name: str, drawer: CashDrawer | None = None) -> CashDrawer:
    target = drawer or CashDrawer(organization_id=location.organization_id, location=location)
    target.name = name.strip()[:40]
    if not target.name:
        raise errors.ValidationError(fields={"name": ["Give the drawer a name."]})
    target.save()
    return target


@transaction.atomic
def open_drawer(
    *, location: Any, drawer_id: UUID | str, opening_float: int, actor: Any
) -> DrawerSession:
    _money(opening_float, "opening_float")
    drawer = CashDrawer.objects.select_for_update().get(
        pk=selectors.get_drawer(location, drawer_id).pk
    )
    if selectors.open_sessions(location).filter(drawer=drawer).exists():
        raise errors.Conflict("This drawer is already open.", code="drawer_open")
    now = timezone.now()
    session = DrawerSession.objects.create(
        organization_id=location.organization_id,
        location=location,
        drawer=drawer,
        business_day=business_day(location, now),
        opened_by=actor,
        opened_at=now,
        opening_float=opening_float,
        created_by=actor,
    )
    DrawerMovement.objects.create(
        organization_id=location.organization_id,
        location=location,
        session=session,
        kind=DrawerMovementKind.FLOAT,
        amount=opening_float,
        actor=actor,
        dedupe_key=f"float:{session.id}",
    )
    audit.record(
        organization_id=location.organization_id,
        location_id=location.id,
        actor_id=actor.pk,
        action="payments.drawer_opened",
        object_type="drawer_session",
        object_id=str(session.id),
        after={"drawer": drawer.name, "opening_float": opening_float},
    )
    return session


@transaction.atomic
def pay_in_out(
    *, session: DrawerSession, kind: str, amount: int, reason: str, actor: Any
) -> DrawerMovement:
    _money(amount, "amount", minimum=1)
    if kind not in (DrawerMovementKind.PAY_IN, DrawerMovementKind.PAY_OUT):
        raise errors.ValidationError(fields={"kind": ["Use pay_in or pay_out."]})
    if not reason.strip():
        raise errors.ValidationError(fields={"reason": ["A reason is required."]})
    session = DrawerSession.objects.select_for_update().get(pk=session.pk)
    if session.status != DrawerStatus.OPEN:
        raise errors.InvalidTransition("This drawer is closed.", code="drawer_closed")
    signed = amount if kind == DrawerMovementKind.PAY_IN else -amount
    if signed < 0 and selectors.expected_cash(session) + signed < 0:
        raise errors.BusinessRuleViolation(
            "There is not that much cash in the drawer.", code="insufficient_cash"
        )
    movement = DrawerMovement.objects.create(
        organization_id=session.organization_id,
        location_id=session.location_id,
        session=session,
        kind=kind,
        amount=signed,
        reason=reason[:80],
        actor=actor,
    )
    audit.record(
        organization_id=session.organization_id,
        location_id=session.location_id,
        actor_id=actor.pk,
        action=f"payments.{kind}",
        object_type="drawer_session",
        object_id=str(session.id),
        after={"amount": amount},
        reason=reason,
    )
    return movement


@transaction.atomic
def close_drawer(*, session: DrawerSession, counted_cash: int, actor: Any) -> DrawerSession:
    """Blind close: the counter enters what they counted; over/short is computed here."""
    _money(counted_cash, "counted_cash")
    session = DrawerSession.objects.select_for_update().get(pk=session.pk)
    if session.status != DrawerStatus.OPEN:
        raise errors.InvalidTransition("This drawer is already closed.", code="drawer_closed")
    expected = selectors.expected_cash(session)
    session.status = DrawerStatus.CLOSED
    session.closed_by = actor
    session.closed_at = timezone.now()
    session.counted_cash = counted_cash
    session.expected_cash = expected
    session.over_short = counted_cash - expected
    session.save()
    audit.record(
        organization_id=session.organization_id,
        location_id=session.location_id,
        actor_id=actor.pk,
        action="payments.drawer_closed",
        object_type="drawer_session",
        object_id=str(session.id),
        after={"counted": counted_cash, "expected": expected, "over_short": session.over_short},
    )
    return session


# --- Receipts (POS-07) -------------------------------------------------------------------------


def email_receipt(*, location: Any, check_id: UUID | str, email: str, actor: Any = None) -> bool:
    from .receipts import receipt_data, receipt_text

    data = receipt_data(location, check_id)
    message = notifications.send_email(
        organization_id=location.organization_id,
        location_id=location.id,
        to=email,
        subject=f"Your receipt from {data['location_name']}",
        body=receipt_text(data),
        kind="receipt",
        dedupe_key=f"receipt:{data['check_id']}:{data['version']}:{email.lower()}",
    )
    return message is not None
