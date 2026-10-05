from __future__ import annotations

from typing import Any
from uuid import UUID

from django.db.models import Q, QuerySet

from apps.core.lookups import get_or_404

from .models import Guest, GuestVisit


def guests(org: Any) -> QuerySet[Guest]:
    return Guest.objects.filter(organization=org, anonymized_at__isnull=True)


def get_guest(org: Any, guest_id: UUID | str, *, include_anonymized: bool = False) -> Guest:
    qs = Guest.objects.filter(organization=org) if include_anonymized else guests(org)
    return get_or_404(qs, guest_id)


def search(org: Any, query: str, *, limit: int = 20) -> QuerySet[Guest]:
    query = (query or "").strip()
    qs = guests(org)
    if not query:
        return qs.order_by("-last_visit_at", "last_name")[:limit]
    digits = "".join(c for c in query if c.isdigit())
    cond = (
        Q(first_name__icontains=query) | Q(last_name__icontains=query) | Q(email__icontains=query)
    )
    if len(digits) >= 3:
        cond |= Q(phone__contains=digits)
    parts = query.split()
    if len(parts) >= 2:
        cond |= Q(first_name__icontains=parts[0], last_name__icontains=parts[-1])
    return qs.filter(cond).order_by("last_name", "first_name")[:limit]


def match(org: Any, *, phone: str = "", email: str = "") -> Guest | None:
    if phone:
        found = guests(org).filter(phone=phone).order_by("created_at").first()
        if found:
            return found
    if email:
        return guests(org).filter(email=email).order_by("created_at").first()
    return None


def visits(guest: Guest, *, limit: int = 50) -> QuerySet[GuestVisit]:
    return guest.visits.select_related("location").order_by("-visited_at")[:limit]


def all_visits(guest: Guest) -> QuerySet[GuestVisit]:
    return guest.visits.select_related("location").order_by("visited_at")


def visit_times(org: Any) -> list[tuple[UUID, Any]]:
    """(guest_id, visited_at) of every visit of non-anonymized guests, oldest first per guest."""
    return list(
        GuestVisit.objects.filter(organization=org, guest__anonymized_at__isnull=True)
        .order_by("guest_id", "visited_at")
        .values_list("guest_id", "visited_at")
    )


def guest_ids_last_seen_at(org: Any, location_id: UUID | str) -> list[UUID]:
    """Guests whose most recent visit was at this location."""
    latest = (
        GuestVisit.objects.filter(organization=org, guest__anonymized_at__isnull=True)
        .order_by("guest_id", "-visited_at")
        .distinct("guest_id")
        .values_list("guest_id", "location_id")
    )
    return [guest_id for guest_id, loc in latest if str(loc) == str(location_id)]


def guests_with_phone(phone: str) -> QuerySet[Guest]:
    """Guests of ANY organization with this phone. Only for SMS STOP replies, which carry no
    tenant: an opt-out of a number applies wherever that number belongs to a guest."""
    return Guest.objects.filter(phone=phone, anonymized_at__isnull=True)


def guest_export(guest: Guest) -> dict[str, Any]:
    return {
        "id": str(guest.id),
        "first_name": guest.first_name,
        "last_name": guest.last_name,
        "phone": guest.phone,
        "email": guest.email,
        "notes": guest.notes,
        "allergies": guest.allergies,
        "tags": guest.tags,
        "marketing_consent": guest.marketing_consent,
        "visit_count": guest.visit_count,
        "no_show_count": guest.no_show_count,
        "created_at": guest.created_at.isoformat(),
    }


def visits_export(guest: Guest) -> list[dict[str, Any]]:
    return [
        {
            "location": v.location.name,
            "source": v.source,
            "visited_at": v.visited_at.isoformat(),
            "covers": v.covers,
            "spend": int(v.spend),
        }
        for v in guest.visits.select_related("location").order_by("visited_at")
    ]
