from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from uuid import UUID

from django.db.models import Q, QuerySet
from django.utils import timezone

from apps.core.lookups import get_or_404

from .models import OPEN_STATUSES, Forecast, Recommendation, RecommendationStatus


def recommendations(location: Any) -> QuerySet[Recommendation]:
    return Recommendation.objects.filter(
        organization_id=location.organization_id, location=location
    )


def feed(
    location: Any,
    permissions: Iterable[str],
    *,
    status: str = "open",
    domain: str | None = None,
    severity: str | None = None,
) -> QuerySet[Recommendation]:
    """What this viewer may see. ``status=open`` hides snoozed items until they wake up."""
    qs = recommendations(location).filter(view_permission__in=list(permissions))
    now = timezone.now()
    if status == "open":
        qs = qs.filter(
            Q(status=RecommendationStatus.OPEN)
            | Q(status=RecommendationStatus.SNOOZED, snoozed_until__lte=now)
        ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
    elif status != "all":
        qs = qs.filter(status=status)
    if domain:
        qs = qs.filter(domain=domain)
    if severity:
        qs = qs.filter(severity=severity)
    return qs.select_related("decided_by").order_by("-created_at")


def get_recommendation(
    location: Any, rec_id: UUID | str, permissions: Iterable[str]
) -> Recommendation:
    return get_or_404(
        recommendations(location).filter(view_permission__in=list(permissions)), pk=rec_id
    )


def open_by_dedupe(location: Any, keys: Iterable[str]) -> dict[str, Recommendation]:
    return {
        r.dedupe_key: r
        for r in recommendations(location).filter(
            dedupe_key__in=list(keys), status__in=OPEN_STATUSES
        )
    }


def forecasts(location: Any, *, subject: str, day: Any) -> QuerySet[Forecast]:
    return Forecast.objects.filter(
        organization_id=location.organization_id, location=location, subject=subject, day=day
    )
