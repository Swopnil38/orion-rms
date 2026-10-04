from __future__ import annotations

from datetime import datetime
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts import selectors as accounts
from apps.accounts.permissions import permissions_for_roles
from apps.audit import services as audit
from apps.core import errors, realtime
from apps.core.events import publish

from . import registry
from .events import RecommendationCreated
from .models import OPEN_STATUSES, Recommendation, RecommendationStatus


def _actor_id(actor: Any) -> int | None:
    return getattr(actor, "pk", None)


def recommend(
    *,
    location: Any,
    domain: str,
    kind: str,
    title: str,
    explanation: str,
    view_permission: str,
    dedupe_key: str,
    model_version: str,
    severity: str = "info",
    evidence: dict[str, Any] | None = None,
    payload: dict[str, Any] | None = None,
    confidence_bp: int | None = None,
    expires_at: datetime | None = None,
    source: str = "rule",
    actor: Any = None,
) -> Recommendation | None:
    """Create a recommendation once per ``dedupe_key`` and location.

    Re-running a rule refreshes an open recommendation's numbers; a decided one (approved,
    dismissed) is never re-opened, so a dismissal sticks. Returns None when nothing changed.
    """
    fields = {
        "domain": domain,
        "kind": kind,
        "severity": severity,
        "title": title[:200],
        "explanation": explanation,
        "evidence": evidence or {},
        "payload": payload or {},
        "model_version": model_version,
        "confidence_bp": confidence_bp,
        "view_permission": view_permission,
        "source": source,
        "expires_at": expires_at,
    }
    existing = Recommendation.objects.filter(location=location, dedupe_key=dedupe_key).first()
    if existing is not None:
        if existing.status not in OPEN_STATUSES:
            return None
        for key, value in fields.items():
            setattr(existing, key, value)
        existing.save()
        return existing
    try:
        with transaction.atomic():
            rec = Recommendation.objects.create(
                organization_id=location.organization_id,
                location=location,
                dedupe_key=dedupe_key,
                created_by=actor,
                **fields,
            )
    except IntegrityError:
        return None  # created concurrently by another run
    publish(
        RecommendationCreated(
            organization_id=location.organization_id,
            location_id=location.id,
            recommendation_id=rec.id,
            domain=domain,
            kind=kind,
            severity=severity,
        )
    )
    transaction.on_commit(
        lambda: realtime.broadcast(
            location.id, "alerts", "alert.created", {"id": str(rec.id), "severity": severity}
        )
    )
    return rec


def _lock_open(rec: Recommendation) -> Recommendation:
    rec = Recommendation.objects.select_for_update().get(pk=rec.pk)
    if rec.status not in OPEN_STATUSES:
        raise errors.InvalidTransition("This was already handled.", code="already_decided")
    if rec.expires_at and rec.expires_at <= timezone.now():
        raise errors.InvalidTransition("This recommendation has expired.", code="expired")
    return rec


def _audit(rec: Recommendation, actor: Any, action: str, **kw: Any) -> None:
    audit.record(
        organization_id=rec.organization_id,
        location_id=rec.location_id,
        actor_id=_actor_id(actor),
        action=action,
        object_type="recommendation",
        object_id=str(rec.id),
        **kw,
    )


@transaction.atomic
def approve(
    *, recommendation: Recommendation, actor: Any, payload: dict[str, Any] | None = None
) -> Recommendation:
    """A person approves; the owning domain executes as that person (Architecture §7.5).

    ``payload`` lets the approver adjust the draft (e.g. PO quantities) before it runs."""
    rec = _lock_open(recommendation)
    action = registry.action_for(rec.kind)
    if action is None:
        raise errors.BusinessRuleViolation(
            "This alert has nothing to approve. Dismiss it once handled.", code="not_actionable"
        )
    roles = accounts.roles_at_location(actor, rec.location)
    if action.permission not in permissions_for_roles(roles):
        raise errors.PermissionDenied("You can't approve this.", code="not_allowed")
    final = payload if payload is not None else rec.payload
    result = action.run(rec, actor, final)
    rec.status = RecommendationStatus.APPROVED
    rec.decided_by = actor
    rec.decided_at = timezone.now()
    rec.result = result
    if payload is not None:
        rec.payload = payload
    rec.save()
    _audit(rec, actor, "intelligence.approved", after={"kind": rec.kind, "result": result})
    return rec


@transaction.atomic
def dismiss(*, recommendation: Recommendation, actor: Any, feedback: str = "") -> Recommendation:
    """Dismissals are kept as feedback for the rule or model (PRD §5.10)."""
    rec = _lock_open(recommendation)
    rec.status = RecommendationStatus.DISMISSED
    rec.decided_by = actor
    rec.decided_at = timezone.now()
    rec.feedback = feedback[:200]
    rec.save()
    _audit(rec, actor, "intelligence.dismissed", reason=rec.feedback)
    return rec


@transaction.atomic
def snooze(*, recommendation: Recommendation, actor: Any, until: datetime) -> Recommendation:
    if until <= timezone.now():
        raise errors.ValidationError(fields={"until": ["Pick a time in the future."]})
    rec = _lock_open(recommendation)
    rec.status = RecommendationStatus.SNOOZED
    rec.snoozed_until = until
    rec.decided_by = actor
    rec.save()
    return rec


@transaction.atomic
def expire_resolved(
    *,
    location: Any,
    dedupe_keys: list[str] | None = None,
    kind: str | None = None,
    keep: set[str] | None = None,
) -> int:
    """Expire open recommendations whose situation has passed (e.g. the late ticket was bumped,
    the course was fired by hand): by exact keys, or every open one of ``kind`` not in ``keep``."""
    qs = Recommendation.objects.filter(
        organization_id=location.organization_id, location=location, status__in=OPEN_STATUSES
    )
    if dedupe_keys is not None:
        qs = qs.filter(dedupe_key__in=dedupe_keys)
    elif kind is not None:
        qs = qs.filter(kind=kind).exclude(dedupe_key__in=list(keep or ()))
    else:
        return 0
    return qs.update(status=RecommendationStatus.EXPIRED, updated_at=timezone.now())


@transaction.atomic
def expire_due(*, now: datetime | None = None) -> int:
    now = now or timezone.now()
    return Recommendation.objects.filter(
        status__in=OPEN_STATUSES, expires_at__isnull=False, expires_at__lte=now
    ).update(status=RecommendationStatus.EXPIRED, updated_at=now)
