"""Post-visit feedback (GST-05): survey link, 2-tap rating, comment, low-score alert.

The comment is guest-supplied text: it is length-limited and stripped of control characters,
stored and returned as plain text only, and never put in notifications or events."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts import permissions as perms
from apps.accounts import selectors as accounts
from apps.core import errors
from apps.core.crypto import new_token
from apps.core.events import publish
from apps.notifications import services as notifications
from apps.orders import selectors as orders_selectors
from apps.tenancy import selectors as tenancy

from . import campaign_services, selectors
from .events import FeedbackReceived
from .models import Channel, Feedback, FeedbackStatus

ANSWER_WINDOW = timedelta(days=14)
MAX_COMMENT = 1000
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_comment(raw: str) -> str:
    return _CONTROL.sub("", raw or "").strip()[:MAX_COMMENT]


@transaction.atomic
def request_for_check(*, organization_id: UUID, check_id: UUID) -> Feedback | None:
    """Queue a survey for a closed check that has a guest. One per check, however often called."""
    org = tenancy.get_organization(organization_id)
    if org is None:
        return None
    cfg = selectors.settings_for(org)
    if not cfg.feedback_enabled:
        return None
    check = orders_selectors.check_by_id(org, check_id)
    if check is None or check.status != "closed" or check.guest_id is None:
        return None
    try:
        with transaction.atomic():
            return Feedback.objects.create(
                organization=org,
                location=check.location,
                guest_id=check.guest_id,
                check_id=check.id,
                send_after=(check.closed_at or timezone.now())
                + timedelta(minutes=cfg.feedback_delay_minutes),
            )
    except IntegrityError:
        return None


def _skip(row: Feedback, reason: str) -> None:
    row.status = FeedbackStatus.SKIPPED
    row.skip_reason = reason
    row.save(update_fields=["status", "skip_reason", "updated_at"])


@transaction.atomic
def send_request(*, feedback_id: UUID, now: datetime | None = None) -> bool:
    """Send one survey link by email (else SMS) outside quiet hours. True when sent."""
    from apps.guests import selectors as guest_selectors

    now = now or timezone.now()
    row = Feedback.objects.select_for_update().select_related("location").get(pk=feedback_id)
    if row.status != FeedbackStatus.PENDING or row.send_after > now:
        return False
    if campaign_services.in_quiet_hours(location=row.location, now=now):
        return False
    org = tenancy.get_organization(row.organization_id)
    guest = (
        guest_selectors.guests(org).filter(pk=row.guest_id).first()
        if org and row.guest_id
        else None
    )
    if guest is None:
        _skip(row, "no_guest")
        return False
    channel, address = (Channel.EMAIL, guest.email) if guest.email else (Channel.SMS, guest.phone)
    if not address:
        _skip(row, "no_address")
        return False
    if selectors.is_opted_out(org, channel, address):
        _skip(row, "opted_out")
        return False
    token = new_token()
    row.token_digest = selectors.feedback_digest(token)
    row.status = FeedbackStatus.SENT
    row.sent_at = now
    row.save(update_fields=["token_digest", "status", "sent_at", "updated_at"])
    link = f"{settings.ORION_FRONTEND_URL}/feedback/{token}"
    place = row.location.name
    first = guest.first_name.strip()
    greeting = f"Hi {first}, " if first else ""
    body = f"{greeting}thanks for visiting {place}. How was it? Two taps: {link}"
    if channel == Channel.EMAIL:
        notifications.send_email(
            organization_id=row.organization_id,
            location_id=row.location_id,
            to=address,
            subject=f"How was your visit to {place}?",
            body=body,
            kind="feedback_request",
            dedupe_key=f"feedback:{row.id}",
        )
    else:
        notifications.send_sms(
            organization_id=row.organization_id,
            location_id=row.location_id,
            to=address,
            body=body,
            kind="feedback_request",
            dedupe_key=f"feedback:{row.id}",
        )
    return True


def send_due(*, now: datetime | None = None) -> int:
    now = now or timezone.now()
    sent = 0
    for feedback_id in list(selectors.pending_feedback(now).values_list("id", flat=True)):
        if send_request(feedback_id=feedback_id, now=now):
            sent += 1
    return sent


def _by_token(token: str, now: datetime) -> Feedback:
    row = selectors.feedback_by_token(token) if token else None
    if row is None or row.status not in (FeedbackStatus.SENT, FeedbackStatus.ANSWERED):
        raise errors.NotFound("This survey link is not valid.")
    if row.sent_at and now - row.sent_at > ANSWER_WINDOW:
        raise errors.NotFound("This survey has closed.")
    return row


def survey_info(*, token: str, now: datetime | None = None) -> dict[str, Any]:
    row = _by_token(token, now or timezone.now())
    return {
        "place": row.location.name,
        "answered": row.status == FeedbackStatus.ANSWERED,
        "rating": row.rating,
    }


@transaction.atomic
def submit(*, token: str, rating: int, comment: str = "", now: datetime | None = None) -> Feedback:
    """Record the answer. The same link can be used again within the window to add a comment
    or change the rating, so the 2-tap flow (rating first, comment after) works."""
    now = now or timezone.now()
    row = _by_token(token, now)
    if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
        raise errors.ValidationError(fields={"rating": ["Choose 1 to 5."]})
    row = Feedback.objects.select_for_update().select_related("location").get(pk=row.pk)
    first_answer = row.status != FeedbackStatus.ANSWERED
    row.rating = rating
    row.comment = clean_comment(comment) if comment else row.comment
    row.status = FeedbackStatus.ANSWERED
    row.answered_at = now
    row.save(update_fields=["rating", "comment", "status", "answered_at", "updated_at"])
    threshold = selectors.settings_for(row.organization_id).low_score_threshold
    low = rating <= threshold
    if first_answer or low:
        publish(
            FeedbackReceived(
                organization_id=row.organization_id,
                location_id=row.location_id,
                feedback_id=row.id,
                rating=rating,
                low=low,
            )
        )
    if low and first_answer:
        _alert_managers(row, rating)
    return row


def _alert_managers(row: Feedback, rating: int) -> None:
    notifications.notify_many(
        user_ids=accounts.users_with_permission(row.location, perms.FEEDBACK_VIEW),
        organization_id=row.organization_id,
        location_id=row.location_id,
        kind="feedback.low_score",
        title=f"Low rating ({rating}/5) at {row.location.name}",
        body="A guest left a low score after their visit. Open feedback to read it.",
        link=f"/m/{row.location_id}/feedback",
    )


@transaction.atomic
def anonymize_guest_feedback(*, guest_id: UUID) -> int:
    """GST-06: drop the link to the guest and the free text; keep the rating for statistics."""
    return Feedback.objects.filter(guest_id=guest_id).update(
        guest=None, comment="", token_digest="", updated_at=timezone.now()
    )
