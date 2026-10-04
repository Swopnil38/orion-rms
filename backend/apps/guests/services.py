from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.audit import services as audit
from apps.core import errors

from . import registry, selectors
from .models import Guest, GuestVisit

GUEST_FIELDS = {
    "first_name",
    "last_name",
    "phone",
    "email",
    "notes",
    "allergies",
    "tags",
    "marketing_consent",
}


def normalize_phone(raw: str, *, default_country: str = "1") -> str:
    """Best-effort E.164 for search and SMS. Real validation belongs to the SMS provider."""
    raw = (raw or "").strip()
    if not raw:
        return ""
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+"):
        return f"+{digits}"
    if len(digits) == 10:
        return f"+{default_country}{digits}"
    if len(digits) == 11 and digits.startswith(default_country):
        return f"+{digits}"
    return f"+{digits}" if digits else ""


def _clean(data: dict[str, Any]) -> dict[str, Any]:
    data = {k: v for k, v in data.items() if k in GUEST_FIELDS}
    if "phone" in data:
        data["phone"] = normalize_phone(data["phone"])
        if data["phone"] and not 8 <= len(data["phone"]) <= 16:
            raise errors.ValidationError(fields={"phone": ["Enter a valid phone number."]})
    if "email" in data:
        data["email"] = (data["email"] or "").strip().lower()
    for key in ("allergies", "tags"):
        if key in data:
            data[key] = list(
                dict.fromkeys(str(v).strip()[:40] for v in data[key] if str(v).strip())
            )
    return data


@transaction.atomic
def create_guest(*, organization: Any, data: dict[str, Any], actor: Any = None) -> Guest:
    data = _clean(data)
    if not (
        data.get("first_name") or data.get("last_name") or data.get("phone") or data.get("email")
    ):
        raise errors.ValidationError("Give the guest a name, phone or email.")
    return Guest.objects.create(organization=organization, created_by=actor, **data)


@transaction.atomic
def update_guest(*, guest: Guest, data: dict[str, Any]) -> Guest:
    if guest.anonymized_at:
        raise errors.BusinessRuleViolation(
            "This guest's data was deleted.", code="guest_anonymized"
        )
    for key, value in _clean(data).items():
        setattr(guest, key, value)
    guest.save()
    return guest


@transaction.atomic
def find_or_create(
    *, organization: Any, name: str = "", phone: str = "", email: str = "", actor: Any = None
) -> Guest | None:
    """Match by phone, then email; otherwise create. Used by host and POS (GST-01)."""
    phone = normalize_phone(phone)
    email = (email or "").strip().lower()
    match = selectors.match(organization, phone=phone, email=email)
    if match is not None:
        return match
    if not (name.strip() or phone or email):
        return None
    first, _, last = name.strip().partition(" ")
    return create_guest(
        organization=organization,
        data={"first_name": first, "last_name": last, "phone": phone, "email": email},
        actor=actor,
    )


@transaction.atomic
def record_visit(
    *,
    guest_id: UUID,
    location: Any,
    source: str,
    source_id: str,
    visited_at: datetime,
    covers: int = 1,
    spend: int = 0,
) -> GuestVisit:
    """Idempotent per (guest, source, source_id); a repeat updates spend/covers."""
    guest = Guest.objects.select_for_update().get(
        pk=guest_id, organization_id=location.organization_id
    )
    visit, created = GuestVisit.objects.get_or_create(
        guest=guest,
        source=source,
        source_id=str(source_id),
        defaults={
            "organization_id": guest.organization_id,
            "location": location,
            "visited_at": visited_at,
            "covers": covers,
            "spend": spend,
        },
    )
    if not created:
        visit.covers = covers
        visit.spend = spend
        visit.save(update_fields=["covers", "spend", "updated_at"])
        return visit
    guest.visit_count = F("visit_count") + 1
    if guest.last_visit_at is None or visited_at > guest.last_visit_at:
        guest.last_visit_at = visited_at
    guest.save(update_fields=["visit_count", "last_visit_at", "updated_at"])
    return visit


@transaction.atomic
def record_no_show(*, guest_id: UUID, organization_id: UUID) -> None:
    Guest.objects.filter(pk=guest_id, organization_id=organization_id).update(
        no_show_count=F("no_show_count") + 1
    )


# --- GST-06 privacy ----------------------------------------------------------------------------


def export_data(*, guest: Guest, actor: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "guest": selectors.guest_export(guest),
        "visits": selectors.visits_export(guest),
    }
    for provider in registry.providers():
        body[provider.name] = provider.export(guest.id)
    audit.record(
        organization_id=guest.organization_id,
        actor_id=getattr(actor, "pk", None),
        action="guests.data_exported",
        object_type="guest",
        object_id=str(guest.id),
    )
    return body


@transaction.atomic
def anonymize(*, guest: Guest, actor: Any, reason: str = "") -> Guest:
    """Delete personal data on request. Financial records stay; they just lose the name."""
    guest = Guest.objects.select_for_update().get(pk=guest.pk)
    if guest.anonymized_at:
        return guest
    guest.first_name = "Deleted"
    guest.last_name = "guest"
    guest.phone = ""
    guest.email = ""
    guest.notes = ""
    guest.allergies = []
    guest.tags = []
    guest.marketing_consent = False
    guest.anonymized_at = timezone.now()
    guest.save()
    for provider in registry.providers():
        provider.anonymize(guest.id)
    audit.record(
        organization_id=guest.organization_id,
        actor_id=getattr(actor, "pk", None),
        action="guests.anonymized",
        object_type="guest",
        object_id=str(guest.id),
        reason=reason,
    )
    return guest
