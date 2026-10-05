"""Segments and campaigns (GST-04): drafting, consent-aware sending, opt-outs, send logs.

Rules every send follows: only guests with marketing consent; never an address that opted out
on that channel; never during the organization's quiet hours at the campaign's location;
every message carries the way to stop (an unsubscribe link, or "Reply STOP")."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core import signing
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.core import errors
from apps.core.events import publish
from apps.guests import selectors as guest_selectors
from apps.guests import services as guest_services
from apps.notifications import services as notifications

from . import selectors
from .events import CampaignSent
from .models import (
    Campaign,
    CampaignRecipient,
    CampaignStatus,
    Channel,
    OptOut,
    RecipientStatus,
    Segment,
)

UNSUBSCRIBE_SALT = "engagement.unsubscribe"
STOP_WORDS = {"STOP", "STOPALL", "UNSUBSCRIBE", "CANCEL", "END", "QUIT"}
START_WORDS = {"START", "UNSTOP"}
SMS_MAX_BODY = 320
SMS_FOOTER = " Reply STOP to opt out."


def _actor_id(actor: Any) -> int | None:
    return getattr(actor, "pk", None)


# --- Segments ----------------------------------------------------------------------------------


def clean_rules(rules: Any) -> dict[str, Any]:
    """Validate a segment definition. Unknown keys are rejected so typos do not silently widen
    an audience."""
    if not isinstance(rules, dict):
        raise errors.ValidationError(fields={"rules": ["Rules must be an object."]})
    unknown = set(rules) - selectors.RULE_KEYS
    if unknown:
        raise errors.ValidationError(fields={"rules": [f"Unknown rule: {sorted(unknown)[0]}."]})
    cleaned: dict[str, Any] = {}
    for key in (
        "min_visits",
        "max_visits",
        "not_visited_days",
        "visited_within_days",
        "min_lifetime_spend",
    ):
        if key in rules:
            value = rules[key]
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise errors.ValidationError(fields={"rules": [f"{key} must be a whole number."]})
            cleaned[key] = value
    if "tags_any" in rules:
        tags = rules["tags_any"]
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            raise errors.ValidationError(fields={"rules": ["tags_any must be a list of tags."]})
        cleaned["tags_any"] = [t.strip()[:40] for t in tags if t.strip()]
    if "tier" in rules:
        if not isinstance(rules["tier"], str):
            raise errors.ValidationError(fields={"rules": ["tier must be a tier name."]})
        cleaned["tier"] = rules["tier"][:40]
    if "churn_risk" in rules:
        cleaned["churn_risk"] = bool(rules["churn_risk"])
    if "last_visit_location_id" in rules:
        try:
            cleaned["last_visit_location_id"] = str(UUID(str(rules["last_visit_location_id"])))
        except ValueError:
            raise errors.ValidationError(
                fields={"rules": ["last_visit_location_id must be a location id."]}
            ) from None
    return cleaned


@transaction.atomic
def save_segment(
    *, organization: Any, name: str, rules: Any, segment: Segment | None = None, actor: Any = None
) -> Segment:
    cleaned = clean_rules(rules)
    target = segment or Segment(organization=organization, created_by=actor)
    target.name = name.strip()[:80]
    if not target.name:
        raise errors.ValidationError(fields={"name": ["Give the segment a name."]})
    target.rules = cleaned
    target.save()
    return target


@transaction.atomic
def archive_segment(*, segment: Segment) -> Segment:
    segment.archived_at = timezone.now()
    segment.save(update_fields=["archived_at", "updated_at"])
    return segment


def preview_audience(
    *, organization: Any, rules: Any, now: datetime | None = None
) -> dict[str, Any]:
    """How many consenting guests a segment reaches, per channel, after opt-outs. Counts only."""
    now = now or timezone.now()
    matched = list(selectors.segment_guests(organization, clean_rules(rules), now))
    reach = {Channel.EMAIL: 0, Channel.SMS: 0}
    for g in matched:
        if g.email and not selectors.is_opted_out(organization, Channel.EMAIL, g.email):
            reach[Channel.EMAIL] += 1
        if g.phone and not selectors.is_opted_out(organization, Channel.SMS, g.phone):
            reach[Channel.SMS] += 1
    return {"matched": len(matched), "email": reach[Channel.EMAIL], "sms": reach[Channel.SMS]}


# --- Campaign drafts ---------------------------------------------------------------------------


def _validate_content(channel: str, subject: str, body: str) -> None:
    if channel not in Channel.values:
        raise errors.ValidationError(fields={"channel": ["Choose email or SMS."]})
    if not body.strip():
        raise errors.ValidationError(fields={"body": ["Write the message."]})
    if channel == Channel.EMAIL and not subject.strip():
        raise errors.ValidationError(fields={"subject": ["Emails need a subject."]})
    if channel == Channel.SMS and len(body) > SMS_MAX_BODY:
        raise errors.ValidationError(
            fields={"body": [f"Text messages are limited to {SMS_MAX_BODY} characters."]}
        )


@transaction.atomic
def create_campaign(
    *,
    location: Any,
    name: str,
    segment_id: UUID,
    channel: str,
    subject: str = "",
    body: str,
    actor: Any,
    source: str = "manual",
) -> Campaign:
    _validate_content(channel, subject, body)
    segment = selectors.get_segment(location.organization, segment_id)
    return Campaign.objects.create(
        organization_id=location.organization_id,
        location=location,
        name=name.strip()[:120] or "Campaign",
        segment=segment,
        channel=channel,
        subject=subject.strip()[:200],
        body=body,
        source=source,
        created_by=actor if _actor_id(actor) else None,
    )


@transaction.atomic
def update_campaign(*, campaign: Campaign, data: dict[str, Any]) -> Campaign:
    campaign = Campaign.objects.select_for_update().get(pk=campaign.pk)
    if campaign.status != CampaignStatus.DRAFT:
        raise errors.InvalidTransition("Only drafts can be edited.", code="not_draft")
    for key in ("name", "channel", "subject", "body"):
        if key in data:
            setattr(campaign, key, data[key])
    if "segment_id" in data:
        campaign.segment = selectors.get_segment(campaign.organization_id, data["segment_id"])
    _validate_content(campaign.channel, campaign.subject, campaign.body)
    campaign.save()
    return campaign


@transaction.atomic
def cancel_campaign(*, campaign: Campaign, actor: Any) -> Campaign:
    campaign = Campaign.objects.select_for_update().get(pk=campaign.pk)
    if campaign.status not in (CampaignStatus.DRAFT, CampaignStatus.SCHEDULED):
        raise errors.InvalidTransition("This campaign was already sent.", code="already_sent")
    campaign.status = CampaignStatus.CANCELLED
    campaign.save(update_fields=["status", "updated_at"])
    audit.record(
        organization_id=campaign.organization_id,
        actor_id=_actor_id(actor),
        action="campaigns.cancelled",
        object_type="campaign",
        object_id=str(campaign.id),
    )
    return campaign


# --- Sending -----------------------------------------------------------------------------------


def in_quiet_hours(*, location: Any, now: datetime) -> bool:
    cfg = selectors.settings_for(location.organization_id)
    hour = now.astimezone(ZoneInfo(location.timezone)).hour
    start, end = cfg.quiet_hours_start, cfg.quiet_hours_end
    if start == end:
        return False
    return hour >= start or hour < end if start > end else start <= hour < end


@transaction.atomic
def send_campaign(*, campaign: Campaign, actor: Any, at: datetime | None = None) -> Campaign:
    """Approve a draft for sending now or at ``at``. Delivery happens in ``process_campaign``,
    outside quiet hours, so a campaign approved at 11pm goes out in the morning."""
    campaign = Campaign.objects.select_for_update().get(pk=campaign.pk)
    if campaign.status != CampaignStatus.DRAFT:
        raise errors.InvalidTransition("Only drafts can be sent.", code="not_draft")
    _validate_content(campaign.channel, campaign.subject, campaign.body)
    now = timezone.now()
    campaign.status = CampaignStatus.SCHEDULED
    campaign.scheduled_at = max(at, now) if at else now
    campaign.save(update_fields=["status", "scheduled_at", "updated_at"])
    audit.record(
        organization_id=campaign.organization_id,
        location_id=campaign.location_id,
        actor_id=_actor_id(actor),
        action="campaigns.scheduled",
        object_type="campaign",
        object_id=str(campaign.id),
        after={"channel": campaign.channel, "scheduled_at": campaign.scheduled_at.isoformat()},
    )
    from .tasks import process_campaign_task

    campaign_id = str(campaign.id)
    transaction.on_commit(lambda: process_campaign_task.delay(campaign_id))
    return campaign


def unsubscribe_link(*, organization_id: UUID, channel: str, address: str) -> str:
    token = signing.dumps(
        {
            "o": str(organization_id),
            "c": channel,
            "a": selectors.normalize_address(channel, address),
        },
        salt=UNSUBSCRIBE_SALT,
    )
    return f"{settings.ORION_FRONTEND_URL}/unsubscribe/{token}"


def render_message(campaign: Campaign, guest: Any, *, address: str) -> tuple[str, str]:
    """(subject, body). Only the guest's first name is interpolated, as plain text."""
    first = guest.first_name.strip() or "there"
    subject = campaign.subject.replace("{first_name}", first)
    body = campaign.body.replace("{first_name}", first)
    if campaign.channel == Channel.SMS:
        return subject, body + SMS_FOOTER
    link = unsubscribe_link(
        organization_id=campaign.organization_id, channel=campaign.channel, address=address
    )
    return (
        subject,
        f"{body}\n\n--\nYou get this because you agreed to hear from us.\nUnsubscribe: {link}",
    )


@transaction.atomic
def process_campaign(*, campaign_id: UUID | str, now: datetime | None = None) -> bool:
    """Send a scheduled campaign if it is due and it is not quiet hours. Idempotent: a guest
    already in the send log is never messaged twice. Returns True when it was sent."""
    now = now or timezone.now()
    campaign = (
        Campaign.objects.select_for_update()
        .select_related("segment", "location", "organization")
        .get(pk=campaign_id)
    )
    if campaign.status != CampaignStatus.SCHEDULED:
        return False
    if campaign.scheduled_at and campaign.scheduled_at > now:
        return False
    if in_quiet_hours(location=campaign.location, now=now):
        return False
    org = campaign.organization
    sent = skipped = 0
    for guest in selectors.segment_guests(org, campaign.segment.rules, now):
        address = guest.email if campaign.channel == Channel.EMAIL else guest.phone
        reason = ""
        if not guest.marketing_consent:
            reason = "no_consent"
        elif not address:
            reason = "no_address"
        elif selectors.is_opted_out(org, campaign.channel, address):
            reason = "opted_out"
        try:
            with transaction.atomic():
                row = CampaignRecipient.objects.create(
                    organization_id=org.id,
                    campaign=campaign,
                    guest=guest,
                    status=RecipientStatus.SKIPPED if reason else RecipientStatus.QUEUED,
                    reason=reason,
                    to=address if not reason else "",
                )
        except IntegrityError:
            continue  # already in the log: a retry after a partial run
        if reason:
            skipped += 1
            continue
        subject, body = render_message(campaign, guest, address=address)
        queue = (
            notifications.send_email
            if campaign.channel == Channel.EMAIL
            else notifications.send_sms
        )
        message = queue(
            organization_id=org.id,
            location_id=campaign.location_id,
            to=address,
            subject=subject,
            body=body,
            kind="campaign",
            dedupe_key=f"campaign:{campaign.id}:{guest.id}",
        )
        if message is not None:
            row.message_id = message.id
            row.save(update_fields=["message_id", "updated_at"])
        sent += 1
    campaign.status = CampaignStatus.SENT
    campaign.sent_at = now
    campaign.sent_count = CampaignRecipient.objects.filter(
        campaign=campaign, status=RecipientStatus.QUEUED
    ).count()
    campaign.skipped_count = CampaignRecipient.objects.filter(
        campaign=campaign, status=RecipientStatus.SKIPPED
    ).count()
    campaign.save(update_fields=["status", "sent_at", "sent_count", "skipped_count", "updated_at"])
    publish(
        CampaignSent(
            organization_id=org.id,
            location_id=campaign.location_id,
            campaign_id=campaign.id,
            sent=sent,
            skipped=skipped,
        )
    )
    return True


def process_due(*, now: datetime | None = None) -> int:
    """Beat entry point: send every due campaign, each in its own transaction."""
    now = now or timezone.now()
    done = 0
    for campaign_id in list(selectors.due_campaigns(now).values_list("id", flat=True)):
        if process_campaign(campaign_id=campaign_id, now=now):
            done += 1
    return done


# --- Opt-outs and consent ----------------------------------------------------------------------


@transaction.atomic
def opt_out(
    *, organization: Any, channel: str, address: str, source: str, guest: Any = None
) -> bool:
    """Record that an address stops getting marketing on a channel. Idempotent."""
    address = selectors.normalize_address(channel, address)
    if channel not in Channel.values or not address:
        raise errors.ValidationError("That address cannot be unsubscribed.")
    try:
        with transaction.atomic():
            OptOut.objects.create(
                organization=organization,
                channel=channel,
                address_hash=selectors.address_hash(channel, address),
                source=source,
                guest=guest,
            )
    except IntegrityError:
        return False
    return True


@transaction.atomic
def opt_in(*, organization: Any, channel: str, address: str) -> int:
    """SMS START: the guest asked to hear from us again."""
    return OptOut.objects.filter(
        organization=organization,
        channel=channel,
        address_hash=selectors.address_hash(channel, address),
    ).delete()[0]


def read_unsubscribe_token(token: str) -> dict[str, str]:
    try:
        data = signing.loads(token, salt=UNSUBSCRIBE_SALT)
        return {
            "organization_id": str(data["o"]),
            "channel": str(data["c"]),
            "address": str(data["a"]),
        }
    except (signing.BadSignature, KeyError):
        raise errors.NotFound("This link is not valid.") from None


@transaction.atomic
def unsubscribe_by_token(*, token: str) -> str:
    """The public unsubscribe link. Returns the channel that was switched off."""
    from apps.tenancy import selectors as tenancy

    data = read_unsubscribe_token(token)
    org = tenancy.get_organization(data["organization_id"])
    if org is None:
        raise errors.NotFound("This link is not valid.")
    guest = (
        guest_selectors.match(org, email=data["address"])
        if data["channel"] == Channel.EMAIL
        else guest_selectors.match(org, phone=data["address"])
    )
    opt_out(
        organization=org,
        channel=data["channel"],
        address=data["address"],
        source="link",
        guest=guest,
    )
    return data["channel"]


def handle_sms_keyword(from_number: str, body: str) -> bool:
    """Inbound SMS: STOP opts the number out of marketing in every organization that has it as
    a guest; START opts it back in. Returns whether the message was a keyword."""
    word = (body or "").strip().upper()
    if word not in STOP_WORDS and word not in START_WORDS:
        return False
    phone = guest_services.normalize_phone(from_number)
    if not phone:
        return False
    seen: set[Any] = set()
    from apps.tenancy import selectors as tenancy

    for guest in guest_selectors.guests_with_phone(phone):
        if guest.organization_id in seen:
            continue
        seen.add(guest.organization_id)
        org = tenancy.get_organization(guest.organization_id)
        if org is None:
            continue
        if word in STOP_WORDS:
            opt_out(
                organization=org, channel=Channel.SMS, address=phone, source="stop", guest=guest
            )
        else:
            opt_in(organization=org, channel=Channel.SMS, address=phone)
    return True


@transaction.atomic
def create_winback_draft(*, location: Any, actor: Any, payload: dict[str, Any]) -> Campaign:
    """Executor target for PULSE: a draft only. A person still reviews and sends it."""
    segment = save_segment(
        organization=location.organization,
        name=str(payload.get("segment_name") or "Win-back")[:80],
        rules=payload.get("rules") or {"churn_risk": True},
        actor=actor,
    )
    return create_campaign(
        location=location,
        name=str(payload.get("name") or "Win-back")[:120],
        segment_id=segment.id,
        channel=payload.get("channel", Channel.EMAIL),
        subject=str(payload.get("subject", "")),
        body=str(payload.get("body", "")),
        actor=actor,
        source="pulse",
    )
