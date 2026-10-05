from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise
from typing import Any
from uuid import UUID

from django.db.models import Count, Exists, OuterRef, QuerySet, Sum
from django.db.models.functions import Coalesce

from apps.core.crypto import keyed_digest
from apps.core.lookups import get_or_404
from apps.floor import selectors as floor
from apps.guests import selectors as guests
from apps.orders import selectors as orders

from .models import (
    Campaign,
    CampaignRecipient,
    EngagementSettings,
    Feedback,
    FeedbackStatus,
    LoyaltyAccount,
    LoyaltyReward,
    LoyaltyTier,
    OptOut,
    PointsEntry,
    Redemption,
    Segment,
)

# --- Settings, tiers, rewards ------------------------------------------------------------------


def settings_for(org: Any) -> EngagementSettings:
    """The organization's settings, or unsaved defaults when it never changed any."""
    org_id = getattr(org, "id", org)
    return EngagementSettings.objects.filter(organization_id=org_id).first() or EngagementSettings(
        organization_id=org_id
    )


def tiers(org: Any) -> QuerySet[LoyaltyTier]:
    return LoyaltyTier.objects.filter(organization=org).order_by("min_points")


def tier_for(org: Any, lifetime_points: int) -> LoyaltyTier | None:
    return (
        tiers(org).filter(min_points__lte=max(lifetime_points, 0)).order_by("-min_points").first()
    )


def rewards(org: Any, *, active_only: bool = False) -> QuerySet[LoyaltyReward]:
    qs = LoyaltyReward.objects.filter(organization=org)
    return qs.filter(is_active=True) if active_only else qs


def get_reward(org: Any, reward_id: UUID | str) -> LoyaltyReward:
    return get_or_404(rewards(org), reward_id)


# --- Loyalty accounts --------------------------------------------------------------------------


def account_for(org: Any, guest_id: UUID | str) -> LoyaltyAccount | None:
    return LoyaltyAccount.objects.filter(organization=org, guest_id=guest_id).first()


def entries(account: LoyaltyAccount, *, limit: int = 50) -> QuerySet[PointsEntry]:
    return PointsEntry.objects.filter(account=account).order_by("-created_at", "-id")[:limit]


def ledger_sum(account: LoyaltyAccount) -> int:
    return int(PointsEntry.objects.filter(account=account).aggregate(s=Sum("points"))["s"] or 0)


def check_points(account: LoyaltyAccount, check_id: UUID) -> int:
    """Net points earned on one check (earn minus reversals)."""
    return int(
        PointsEntry.objects.filter(
            account=account, check_id=check_id, kind__in=("earn", "earn_reversal")
        ).aggregate(s=Sum("points"))["s"]
        or 0
    )


def get_redemption(org: Any, location: Any, redemption_id: UUID | str) -> Redemption:
    return get_or_404(
        Redemption.objects.filter(organization=org, location=location).select_related("reward"),
        redemption_id,
    )


def active_redemptions_for_check(org: Any, check_id: UUID) -> QuerySet[Redemption]:
    return Redemption.objects.filter(organization=org, check_id=check_id, status="active")


def check_redemptions(org: Any, check_id: UUID) -> QuerySet[Redemption]:
    return Redemption.objects.filter(organization=org, check_id=check_id).select_related("reward")


# --- Opt-outs ----------------------------------------------------------------------------------


def normalize_address(channel: str, address: str) -> str:
    address = (address or "").strip()
    return address.lower() if channel == "email" else address


def address_hash(channel: str, address: str) -> str:
    return keyed_digest(f"{channel}:{normalize_address(channel, address)}", purpose="optout")


def is_opted_out(org: Any, channel: str, address: str) -> bool:
    return OptOut.objects.filter(
        organization=org, channel=channel, address_hash=address_hash(channel, address)
    ).exists()


# --- Segments and campaigns --------------------------------------------------------------------

RULE_KEYS = {
    "min_visits",
    "max_visits",
    "not_visited_days",
    "visited_within_days",
    "min_lifetime_spend",
    "tags_any",
    "tier",
    "churn_risk",
    "last_visit_location_id",
}


def segments(org: Any) -> QuerySet[Segment]:
    return Segment.objects.filter(organization=org, archived_at__isnull=True).order_by("name")


def get_segment(org: Any, segment_id: UUID | str) -> Segment:
    return get_or_404(Segment.objects.filter(organization=org), segment_id)


def segment_guests(org: Any, rules: dict[str, Any], now: datetime) -> QuerySet[Any]:
    """Guests matching ``rules`` who consented to marketing (GST-04). Consent is not a rule a
    manager can switch off: nobody without it is ever in an audience."""
    qs = guests.guests(org).filter(marketing_consent=True)
    if "min_visits" in rules:
        qs = qs.filter(visit_count__gte=int(rules["min_visits"]))
    if "max_visits" in rules:
        qs = qs.filter(visit_count__lte=int(rules["max_visits"]))
    if "not_visited_days" in rules:
        qs = qs.filter(last_visit_at__lt=now - timedelta(days=int(rules["not_visited_days"])))
    if "visited_within_days" in rules:
        qs = qs.filter(last_visit_at__gte=now - timedelta(days=int(rules["visited_within_days"])))
    if "min_lifetime_spend" in rules:
        qs = qs.annotate(_spend=Coalesce(Sum("visits__spend"), 0)).filter(
            _spend__gte=int(rules["min_lifetime_spend"])
        )
    if rules.get("tags_any"):
        qs = qs.filter(tags__overlap=list(rules["tags_any"]))
    if rules.get("tier"):
        qs = qs.filter(
            Exists(
                LoyaltyAccount.objects.filter(
                    guest_id=OuterRef("pk"), organization=org, tier=rules["tier"]
                )
            )
        )
    if rules.get("last_visit_location_id"):
        qs = qs.filter(pk__in=guests.guest_ids_last_seen_at(org, rules["last_visit_location_id"]))
    if rules.get("churn_risk"):
        qs = qs.filter(pk__in=list(churn_risk(org, now)))
    return qs


def campaigns(org: Any) -> QuerySet[Campaign]:
    return (
        Campaign.objects.filter(organization=org).select_related("segment").order_by("-created_at")
    )


def get_campaign(org: Any, campaign_id: UUID | str) -> Campaign:
    return get_or_404(campaigns(org), campaign_id)


def recipients(campaign: Campaign) -> QuerySet[CampaignRecipient]:
    return CampaignRecipient.objects.filter(campaign=campaign).select_related("guest")


def due_campaigns(now: datetime) -> QuerySet[Campaign]:
    """Scheduled campaigns whose time has come, across organizations (for the beat task)."""
    return Campaign.objects.filter(status="scheduled", scheduled_at__lte=now).select_related(
        "location"
    )


# --- Churn risk (AI-PULSE) ---------------------------------------------------------------------

CHURN_MIN_VISITS = 3  # fewer visits and there is no pattern to break
CHURN_MIN_GAP_DAYS = 7  # a daily regular's "gap" is floored so a short pause is not churn
CHURN_OVERDUE_FACTOR = 2  # at risk once silent for twice the usual gap
CHURN_MAX_DAYS = 365  # silent for a year: lapsed, not "at risk"
CHURN_MODEL_VERSION = "pulse-churn-v1"


@dataclass(frozen=True)
class ChurnInfo:
    visits: int
    days_since_last: int
    mean_gap_days: int
    risk_bp: int  # 0..10000: 5000 at the overdue threshold, 10000 at twice that


def churn_risk(org: Any, now: datetime) -> dict[UUID, ChurnInfo]:
    """Consenting guests whose silence is long compared with their own visiting rhythm."""
    consented = set(guests.guests(org).filter(marketing_consent=True).values_list("id", flat=True))
    by_guest: dict[UUID, list[datetime]] = defaultdict(list)
    for guest_id, visited_at in guests.visit_times(org):
        if guest_id in consented:
            by_guest[guest_id].append(visited_at)
    result: dict[UUID, ChurnInfo] = {}
    for guest_id, times in by_guest.items():
        if len(times) < CHURN_MIN_VISITS:
            continue
        gaps = [(b - a).total_seconds() / 86_400 for a, b in pairwise(times)]
        mean_gap = max(sum(gaps) / len(gaps), CHURN_MIN_GAP_DAYS)
        silent = (now - times[-1]).total_seconds() / 86_400
        if silent > CHURN_MAX_DAYS or silent < mean_gap * CHURN_OVERDUE_FACTOR:
            continue
        ratio_x100 = int(silent * 100 / mean_gap)
        result[guest_id] = ChurnInfo(
            visits=len(times),
            days_since_last=int(silent),
            mean_gap_days=round(mean_gap),
            risk_bp=min(10_000, ratio_x100 * 25),
        )
    return result


# --- Guest DNA (GST-02) ------------------------------------------------------------------------


def guest_dna(org: Any, guest: Any, now: datetime) -> dict[str, Any]:
    """A derived profile. Operational facts (visits, spend, allergies, tags) are always shown to
    staff; preferences and predictions are only derived for guests who consented to marketing."""
    visits = list(guests.all_visits(guest))
    spends = [int(v.spend) for v in visits]
    lifetime = sum(spends)
    times = [v.visited_at for v in visits]
    gaps = [(b - a).total_seconds() / 86_400 for a, b in pairwise(times)]
    recent = [t for t in times if t >= now - timedelta(days=90)]
    paid_visits = [s for s in spends if s > 0]
    dna: dict[str, Any] = {
        "guest_id": str(guest.id),
        "visit_count": guest.visit_count,
        "no_show_count": guest.no_show_count,
        "first_visit_at": times[0] if times else None,
        "last_visit_at": guest.last_visit_at,
        "lifetime_spend": lifetime,
        "average_spend": lifetime // len(paid_visits) if paid_visits else 0,
        "average_days_between_visits": round(sum(gaps) / len(gaps), 1) if gaps else None,
        "visits_per_month": round(len(recent) / 3, 1),
        "allergies": list(guest.allergies),
        "tags": list(guest.tags),
        "consent": {"marketing": guest.marketing_consent},
        "loyalty": None,
        "preferences": None,
        "churn": None,
    }
    account = account_for(org, guest.id)
    if account is not None:
        dna["loyalty"] = {
            "tier": account.tier,
            "balance": account.balance,
            "lifetime_points": account.lifetime_points,
        }
    if not guest.marketing_consent:
        return dna
    closed = list(orders.guest_closed_checks(org, guest.id))
    servers = Counter(c.server.full_name for c in closed if c.server_id)
    locations = Counter(v.location.name for v in visits)
    sections = floor.guest_section_counts(org, guest.id)
    dna["preferences"] = {
        "favorite_items": orders.guest_favorite_items(org, guest.id),
        "preferred_server": servers.most_common(1)[0][0] if servers else None,
        "preferred_section": sections[0][0] if sections else None,
        "preferred_location": locations.most_common(1)[0][0] if locations else None,
    }
    info = churn_risk(org, now).get(guest.id)
    dna["churn"] = (
        {
            "at_risk": True,
            "risk_bp": info.risk_bp,
            "days_since_last_visit": info.days_since_last,
            "usual_days_between_visits": info.mean_gap_days,
            "model_version": CHURN_MODEL_VERSION,
        }
        if info
        else {"at_risk": False}
    )
    return dna


# --- Feedback ----------------------------------------------------------------------------------


def feedback_by_token(token: str) -> Feedback | None:
    """Public lookup by the secret link token (stored only as a keyed digest)."""
    return (
        Feedback.objects.filter(token_digest=keyed_digest(token, purpose="feedback"))
        .select_related("location")
        .first()
    )


def feedback_digest(token: str) -> str:
    return keyed_digest(token, purpose="feedback")


def feedback_list(location: Any, *, max_rating: int | None = None) -> QuerySet[Feedback]:
    qs = Feedback.objects.filter(
        organization_id=location.organization_id, location=location, status=FeedbackStatus.ANSWERED
    ).select_related("guest")
    if max_rating is not None:
        qs = qs.filter(rating__lte=max_rating)
    return qs.order_by("-answered_at")


def feedback_since(location: Any, since: datetime) -> QuerySet[Feedback]:
    return feedback_list(location).filter(answered_at__gte=since)


def feedback_summary(location: Any, since: datetime) -> dict[str, Any]:
    rows = feedback_since(location, since).order_by().values("rating").annotate(n=Count("id"))
    distribution = dict.fromkeys(range(1, 6), 0)
    for r in rows:
        distribution[int(r["rating"] or 0)] = int(r["n"])
    total = sum(distribution.values())
    score_x100 = sum(k * v for k, v in distribution.items()) * 100 // total if total else 0
    return {
        "responses": total,
        "average_rating_x100": score_x100,  # 435 = 4.35 stars
        "distribution": distribution,
        "sent": Feedback.objects.filter(
            organization_id=location.organization_id,
            location=location,
            sent_at__gte=since,
        ).count(),
    }


def pending_feedback(now: datetime) -> QuerySet[Feedback]:
    """Surveys due to be sent, across organizations (for the beat task)."""
    return Feedback.objects.filter(
        status=FeedbackStatus.PENDING, send_after__lte=now
    ).select_related("location", "guest")
