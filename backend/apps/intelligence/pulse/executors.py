"""Approving a PULSE recommendation creates a DRAFT campaign; a person still sends it."""

from __future__ import annotations

from typing import Any

from apps.accounts import permissions as perms
from apps.engagement import campaign_services

from ..registry import register


@register("pulse.winback_campaign", permission=perms.CAMPAIGNS_MANAGE)
def create_winback_draft(rec: Any, actor: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """The audience always comes from the recommendation, never from the approver's edits; the
    approver may rewrite the copy and name."""
    final = {**rec.payload, **{k: payload[k] for k in ("name", "subject", "body") if k in payload}}
    final["rules"] = rec.payload["rules"]
    final["channel"] = rec.payload["channel"]
    campaign = campaign_services.create_winback_draft(
        location=rec.location, actor=actor, payload=final
    )
    return {"campaign_id": str(campaign.id), "status": campaign.status}
