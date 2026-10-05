"""Loyalty (GST-03) and program settings. Campaigns and feedback are in sibling modules."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts import permissions as perms
from apps.accounts import services as accounts
from apps.audit import services as audit
from apps.core import errors
from apps.core.events import publish
from apps.guests import selectors as guest_selectors
from apps.orders import selectors as orders_selectors
from apps.orders import services as orders
from apps.tenancy import selectors as tenancy

from . import selectors
from .events import PointsChanged
from .models import (
    EngagementSettings,
    EntryKind,
    LoyaltyAccount,
    LoyaltyReward,
    LoyaltyTier,
    PointsEntry,
    Redemption,
    RedemptionStatus,
)

DEFAULT_TIERS = (
    ("Bronze", 0, 10_000),
    ("Silver", 500, 11_000),
    ("Gold", 1_500, 12_500),
    ("Obsidian", 5_000, 15_000),
)
SETTINGS_FIELDS = (
    "points_per_unit",
    "quiet_hours_start",
    "quiet_hours_end",
    "feedback_enabled",
    "feedback_delay_minutes",
    "low_score_threshold",
)


def _actor_id(actor: Any) -> int | None:
    return getattr(actor, "pk", None)


# --- Settings and catalog ----------------------------------------------------------------------


@transaction.atomic
def ensure_program(*, organization: Any) -> EngagementSettings:
    """Create the settings row and the Bronze..Obsidian tiers the first time they are needed."""
    row = EngagementSettings.objects.filter(organization=organization).first()
    if row is None:
        try:
            with transaction.atomic():
                row = EngagementSettings.objects.create(organization=organization)
        except IntegrityError:
            row = EngagementSettings.objects.get(organization=organization)
    if not LoyaltyTier.objects.filter(organization=organization).exists():
        for name, minimum, multiplier in DEFAULT_TIERS:
            LoyaltyTier.objects.get_or_create(
                organization=organization,
                name=name,
                defaults={"min_points": minimum, "earn_multiplier_bp": multiplier},
            )
    return row


@transaction.atomic
def update_settings(*, organization: Any, data: dict[str, Any], actor: Any) -> EngagementSettings:
    row = ensure_program(organization=organization)
    for key in SETTINGS_FIELDS:
        if key in data:
            setattr(row, key, data[key])
    if not (0 <= row.quiet_hours_start <= 23 and 0 <= row.quiet_hours_end <= 23):
        raise errors.ValidationError(fields={"quiet_hours_start": ["Use an hour from 0 to 23."]})
    if not 1 <= row.low_score_threshold <= 4:
        raise errors.ValidationError(fields={"low_score_threshold": ["Use 1 to 4."]})
    row.save()
    audit.record(
        organization_id=organization.id,
        actor_id=_actor_id(actor),
        action="engagement.settings_updated",
        object_type="engagement_settings",
        object_id=str(row.id),
        after={k: getattr(row, k) for k in SETTINGS_FIELDS},
    )
    return row


@transaction.atomic
def save_tier(
    *, organization: Any, data: dict[str, Any], tier: LoyaltyTier | None = None, actor: Any = None
) -> LoyaltyTier:
    target = tier or LoyaltyTier(organization=organization, created_by=actor)
    for key in ("name", "min_points", "earn_multiplier_bp"):
        if key in data:
            setattr(target, key, data[key])
    if target.earn_multiplier_bp < 10_000:
        raise errors.ValidationError(fields={"earn_multiplier_bp": ["At least 1.0x."]})
    try:
        with transaction.atomic():
            target.save()
    except IntegrityError:
        raise errors.ValidationError(
            fields={"name": ["A tier with this name or threshold already exists."]}
        ) from None
    return target


@transaction.atomic
def save_reward(
    *,
    organization: Any,
    data: dict[str, Any],
    reward: LoyaltyReward | None = None,
    actor: Any = None,
) -> LoyaltyReward:
    target = reward or LoyaltyReward(organization=organization, created_by=actor)
    for key in ("name", "points_cost", "discount_amount", "requires_approval", "is_active"):
        if key in data:
            setattr(target, key, data[key])
    if int(target.points_cost) <= 0 or int(target.discount_amount) <= 0:
        raise errors.ValidationError(fields={"points_cost": ["Points and value must be positive."]})
    target.save()
    return target


# --- Ledger ------------------------------------------------------------------------------------


def _lock_account(*, organization: Any, guest_id: UUID) -> LoyaltyAccount:
    """The guest's account, created on first use, locked for the rest of the transaction."""
    guest = guest_selectors.get_guest(organization, guest_id)  # raises for deleted guests
    ensure_program(organization=organization)
    if not LoyaltyAccount.objects.filter(organization=organization, guest_id=guest.id).exists():
        base = selectors.tier_for(organization, 0)
        try:
            with transaction.atomic():
                LoyaltyAccount.objects.create(
                    organization=organization, guest_id=guest.id, tier=base.name if base else ""
                )
        except IntegrityError:
            pass  # created concurrently
    return LoyaltyAccount.objects.select_for_update().get(
        organization=organization, guest_id=guest.id
    )


def _post(
    account: LoyaltyAccount,
    *,
    kind: str,
    points: int,
    location: Any = None,
    check_id: UUID | None = None,
    redemption_id: UUID | None = None,
    note: str = "",
    actor: Any = None,
) -> PointsEntry:
    """Append a ledger entry and update the cached balance, tier and lifetime points together.
    The caller holds the account lock. Lifetime points follow earns, reversals and adjustments,
    not redemptions, so spending points never costs a guest their tier."""
    account.balance += points
    if kind in (EntryKind.EARN, EntryKind.EARN_REVERSAL, EntryKind.ADJUST):
        account.lifetime_points += points
    old_tier = account.tier
    tier = selectors.tier_for(account.organization_id, account.lifetime_points)
    account.tier = tier.name if tier else ""
    account.save(update_fields=["balance", "lifetime_points", "tier", "updated_at"])
    entry = PointsEntry.objects.create(
        organization_id=account.organization_id,
        account=account,
        location=location,
        kind=kind,
        points=points,
        balance_after=account.balance,
        check_id=check_id,
        redemption_id=redemption_id,
        note=note[:200],
        created_by=actor if _actor_id(actor) else None,
    )
    publish(
        PointsChanged(
            organization_id=account.organization_id,
            guest_id=account.guest_id,
            kind=kind,
            points=points,
            tier=account.tier,
            tier_changed=old_tier != account.tier,
        )
    )
    return entry


def points_for_spend(*, org: Any, net_cents: int, tier_multiplier_bp: int) -> int:
    """Whole points: ``points_per_unit`` per 1.00 of net spend, times the tier multiplier."""
    per_unit = selectors.settings_for(org).points_per_unit
    base = max(net_cents, 0) * per_unit // 100
    return base * tier_multiplier_bp // 10_000


@transaction.atomic
def sync_check_earn(*, organization_id: UUID, check_id: UUID) -> int:
    """Make the points earned on a check match its state: closed checks earn, reopened or voided
    ones give their points back. Idempotent: replays and re-closes post only the difference.
    Returns the points posted (signed)."""
    org = tenancy.get_organization(organization_id)
    if org is None:
        return 0
    check = orders_selectors.check_by_id(org, check_id)
    if check is None or check.guest_id is None:
        return 0
    try:
        account = _lock_account(organization=org, guest_id=check.guest_id)
    except errors.NotFound:
        return 0  # the guest was deleted
    if account.closed_at is not None:
        return 0
    target = 0
    if check.status == "closed":
        tier = selectors.tiers(org).filter(name=account.tier).first()
        net = int(check.total) - int(check.tax_total)
        target = points_for_spend(
            org=org,
            net_cents=net,
            tier_multiplier_bp=tier.earn_multiplier_bp if tier else 10_000,
        )
    delta = target - selectors.check_points(account, check.id)
    if delta == 0:
        return 0
    _post(
        account,
        kind=EntryKind.EARN if delta > 0 else EntryKind.EARN_REVERSAL,
        points=delta,
        location=check.location,
        check_id=check.id,
        note=f"Check #{check.number}",
    )
    return delta


@transaction.atomic
def adjust_points(
    *, organization: Any, guest_id: UUID, points: int, reason: str, actor: Any
) -> int:
    """A manager's manual correction; always audited and needs a reason."""
    if points == 0 or not reason.strip():
        raise errors.ValidationError(fields={"reason": ["Give a non-zero amount and a reason."]})
    account = _lock_account(organization=organization, guest_id=guest_id)
    if account.closed_at is not None:
        raise errors.BusinessRuleViolation("This account is closed.", code="account_closed")
    if account.balance + points < 0:
        raise errors.BusinessRuleViolation(
            "That would take the balance below zero.", code="insufficient_points"
        )
    _post(account, kind=EntryKind.ADJUST, points=points, note=reason, actor=actor)
    audit.record(
        organization_id=organization.id,
        actor_id=_actor_id(actor),
        action="loyalty.points_adjusted",
        object_type="guest",
        object_id=str(guest_id),
        after={"points": points, "balance": account.balance},
        reason=reason,
    )
    return account.balance


# --- Redemption at the POS (GST-03) -------------------------------------------------------------


@transaction.atomic
def redeem(
    *, location: Any, check_id: UUID, reward_id: UUID, actor: Any, approval_token: str | None = None
) -> Redemption:
    """Spend points on a reward: a fixed-amount discount on an open check, applied through the
    orders service, and the points ledger entry, in one transaction.

    Anyone with ``loyalty.redeem`` can redeem an ordinary reward; a reward flagged
    ``requires_approval`` needs ``loyalty.redeem_approve`` or a manager's approval token. The
    discount never exceeds what is left to discount on the check."""
    org = location.organization
    check = orders_selectors.get_check(location, check_id, lock=True)
    if check.status != "open":
        raise errors.InvalidTransition(
            "Rewards can only be applied to an open check.", code="not_open"
        )
    if check.guest_id is None:
        raise errors.BusinessRuleViolation(
            "Add the guest to the check first.", code="no_guest_on_check"
        )
    reward = selectors.get_reward(org, reward_id)
    if not reward.is_active:
        raise errors.BusinessRuleViolation(
            "That reward is no longer offered.", code="reward_inactive"
        )
    action = perms.LOYALTY_REDEEM_APPROVE if reward.requires_approval else perms.LOYALTY_REDEEM
    approver = accounts.authorize(
        location=location, actor=actor, action=action, approval_token=approval_token
    )
    account = _lock_account(organization=org, guest_id=check.guest_id)
    if account.closed_at is not None:
        raise errors.BusinessRuleViolation("This account is closed.", code="account_closed")
    if account.balance < reward.points_cost:
        raise errors.BusinessRuleViolation(
            f"Not enough points: {account.balance} available, {reward.points_cost} needed.",
            code="insufficient_points",
        )
    value = min(int(reward.discount_amount), int(check.subtotal) - int(check.discount_total))
    if value <= 0:
        raise errors.BusinessRuleViolation(
            "There is nothing left on this check to discount.", code="nothing_to_discount"
        )
    orders.apply_discount(
        check=check,
        actor=actor,
        kind="amount",
        value=value,
        name=f"Reward: {reward.name}"[:80],
        reason="Loyalty reward",
        authorized_by=approver,
    )
    applied = orders_selectors.latest_discount(check)
    if applied is None:  # pragma: no cover - apply_discount just created it
        raise errors.BusinessRuleViolation("The discount could not be applied.")
    redemption = Redemption.objects.create(
        organization_id=org.id,
        account=account,
        reward=reward,
        location=location,
        check_id=check.id,
        applied_discount_id=applied.id,
        points=reward.points_cost,
        discount_amount=value,
        approved_by=approver if approver.pk != _actor_id(actor) else None,
        created_by=actor if _actor_id(actor) else None,
    )
    _post(
        account,
        kind=EntryKind.REDEEM,
        points=-reward.points_cost,
        location=location,
        check_id=check.id,
        redemption_id=redemption.id,
        note=reward.name,
        actor=actor,
    )
    audit.record(
        organization_id=org.id,
        location_id=location.id,
        actor_id=_actor_id(actor),
        action="loyalty.redeemed",
        object_type="check",
        object_id=str(check.id),
        after={
            "reward": reward.name,
            "points": reward.points_cost,
            "discount": value,
            "approved_by": approver.pk,
        },
    )
    return redemption


def _reverse(redemption: Redemption, *, actor: Any, note: str) -> None:
    account = LoyaltyAccount.objects.select_for_update().get(pk=redemption.account_id)
    redemption.status = RedemptionStatus.REVERSED
    redemption.reversed_at = timezone.now()
    redemption.save(update_fields=["status", "reversed_at", "updated_at"])
    if account.closed_at is None:
        _post(
            account,
            kind=EntryKind.REDEEM_REVERSAL,
            points=redemption.points,
            location=redemption.location,
            check_id=redemption.check_id,
            redemption_id=redemption.id,
            note=note,
            actor=actor,
        )


@transaction.atomic
def reverse_redemption(*, location: Any, redemption_id: UUID, actor: Any) -> Redemption:
    """Take a reward off an open check and give the points back."""
    org = location.organization
    redemption = selectors.get_redemption(org, location, redemption_id)
    redemption = Redemption.objects.select_for_update().get(pk=redemption.pk)
    if redemption.status != RedemptionStatus.ACTIVE:
        return redemption
    check = orders_selectors.get_check(location, redemption.check_id, lock=True)
    if check.status != "open":
        raise errors.InvalidTransition(
            "This check is already closed; the reward cannot be taken back.", code="not_open"
        )
    if orders_selectors.discount_is_active(org, redemption.applied_discount_id):
        orders.remove_discount(check=check, applied_id=redemption.applied_discount_id, actor=actor)
    _reverse(redemption, actor=actor, note="Reward removed from check")
    audit.record(
        organization_id=org.id,
        location_id=location.id,
        actor_id=_actor_id(actor),
        action="loyalty.redemption_reversed",
        object_type="check",
        object_id=str(check.id),
        after={"points": redemption.points},
    )
    return redemption


@transaction.atomic
def release_redemptions_for_check(*, organization_id: UUID, check_id: UUID) -> int:
    """A voided check never used its rewards: give the points back."""
    n = 0
    org = tenancy.get_organization(organization_id)
    if org is None:
        return 0
    for r in selectors.active_redemptions_for_check(org, check_id).select_for_update():
        _reverse(r, actor=None, note="Check voided")
        n += 1
    return n


# --- Guest privacy (GST-06) -----------------------------------------------------------------------


@transaction.atomic
def forfeit_account(*, guest_id: UUID) -> int:
    """A deleted guest's points are forfeited and the account closed. The ledger itself holds no
    personal data, so its rows stay (it is append-only)."""
    account = LoyaltyAccount.objects.select_for_update().filter(guest_id=guest_id).first()
    if account is None or account.closed_at is not None:
        return 0
    if account.balance != 0:
        _post(account, kind=EntryKind.FORFEIT, points=-account.balance, note="Guest data deleted")
    account.closed_at = timezone.now()
    account.tier = ""
    account.save(update_fields=["closed_at", "tier", "updated_at"])
    return 1
