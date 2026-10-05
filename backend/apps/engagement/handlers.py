"""Reactions to other domains' events, the SMS STOP handler and the GDPR registry entry."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from apps.core.events import subscribe
from apps.guests import registry as guest_registry
from apps.notifications import services as notifications
from apps.orders.events import CheckClosed, CheckReopened, CheckVoided

from . import campaign_services, feedback_services, services, tasks


@subscribe(CheckClosed)
def on_check_closed(event: CheckClosed) -> None:
    """GST-03: points are earned on closed checks; GST-05: the survey is queued."""
    org, check = str(event.organization_id), str(event.check_id)
    tasks.sync_check_points.delay(org, check)
    tasks.queue_feedback_request.delay(org, check)


@subscribe(CheckReopened)
def on_check_reopened(event: CheckReopened) -> None:
    tasks.sync_check_points.delay(str(event.organization_id), str(event.check_id))


@subscribe(CheckVoided)
def on_check_voided(event: CheckVoided) -> None:
    tasks.release_check_redemptions.delay(str(event.organization_id), str(event.check_id))


# --- GST-06: personal data export and deletion -------------------------------------------------


def export_guest(guest_id: UUID) -> list[dict[str, Any]]:
    from .models import CampaignRecipient, Feedback, LoyaltyAccount, OptOut, PointsEntry

    rows: list[dict[str, Any]] = []
    account = LoyaltyAccount.objects.filter(guest_id=guest_id).first()
    if account is not None:
        rows.append(
            {
                "type": "loyalty_account",
                "tier": account.tier,
                "balance": account.balance,
                "lifetime_points": account.lifetime_points,
                "closed": account.closed_at is not None,
            }
        )
        rows += [
            {
                "type": "loyalty_entry",
                "kind": e.kind,
                "points": e.points,
                "at": e.created_at.isoformat(),
                "note": e.note,
            }
            for e in PointsEntry.objects.filter(account=account).order_by("created_at")
        ]
    rows += [
        {
            "type": "feedback",
            "rating": f.rating,
            "comment": f.comment,
            "answered_at": f.answered_at.isoformat() if f.answered_at else None,
        }
        for f in Feedback.objects.filter(guest_id=guest_id).order_by("created_at")
    ]
    rows += [
        {
            "type": "campaign_message",
            "campaign": r.campaign.name,
            "status": r.status,
            "reason": r.reason,
            "at": r.created_at.isoformat(),
        }
        for r in CampaignRecipient.objects.filter(guest_id=guest_id).select_related("campaign")
    ]
    rows += [
        {"type": "marketing_opt_out", "channel": o.channel, "source": o.source}
        for o in OptOut.objects.filter(guest_id=guest_id)
    ]
    return rows


def anonymize_guest(guest_id: UUID) -> int:
    """Forfeit points, drop survey text and the addresses in the send log. Opt-outs stay: they
    hold only a keyed hash, and forgetting them would let marketing resume."""
    from .models import CampaignRecipient

    n = services.forfeit_account(guest_id=guest_id)
    n += feedback_services.anonymize_guest_feedback(guest_id=guest_id)
    n += CampaignRecipient.objects.filter(guest_id=guest_id).update(guest=None, to="")
    return n


guest_registry.register("engagement", export=export_guest, anonymize=anonymize_guest)
notifications.register_inbound_sms_handler(campaign_services.handle_sms_keyword)
