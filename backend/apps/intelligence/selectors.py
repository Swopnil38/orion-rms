from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID

from django.db.models import Q, QuerySet
from django.utils import timezone

from apps.core.lookups import get_or_404
from apps.menu import selectors as menu

from .models import OPEN_STATUSES, Forecast, Recommendation, RecommendationStatus, SageSettings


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


def forecast_rows(
    location: Any, *, subject: str, days: Iterable[date], model_version: str
) -> QuerySet[Forecast]:
    """Stored forecasts of one model for a set of days (ATLAS readers)."""
    return Forecast.objects.filter(
        organization_id=location.organization_id,
        location=location,
        subject=subject,
        day__in=list(days),
        model_version=model_version,
    )


@dataclass
class ForecastDay:
    day: date
    model_version: str
    covers: Forecast | None
    sales: Forecast | None
    covers_by_hour: list[Forecast]
    top_items: list[tuple[Forecast, str]]  # (day row, item name)
    generated_at: datetime | None


def forecast_day(location: Any, day: date, *, model_version: str, top: int = 10) -> ForecastDay:
    """AI-ATLAS: the stored forecast for one day: covers by hour and the busiest items."""
    rows = list(
        Forecast.objects.filter(
            organization_id=location.organization_id,
            location=location,
            day=day,
            model_version=model_version,
        )
        .filter(Q(subject__in=["covers", "sales"]) | Q(subject="item", hour__isnull=True))
        .order_by("subject", "hour")
    )
    by_subject: dict[str, list[Forecast]] = {}
    for r in rows:
        by_subject.setdefault(r.subject, []).append(r)
    covers = by_subject.get("covers", [])
    items = sorted(by_subject.get("item", []), key=lambda r: (-r.value, str(r.subject_id)))[:top]
    names = menu.item_names(location.organization, [r.subject_id for r in items if r.subject_id])
    return ForecastDay(
        day=day,
        model_version=model_version,
        covers=next((r for r in covers if r.hour is None), None),
        sales=next(iter(by_subject.get("sales", [])), None),
        covers_by_hour=[r for r in covers if r.hour is not None],
        top_items=[(r, names.get(r.subject_id, "")) for r in items],  # type: ignore[arg-type]
        generated_at=max((r.created_at for r in rows), default=None),
    )


def upsell_enabled(location: Any) -> bool:
    """POS-10 switch; on until a manager turns it off."""
    row = SageSettings.objects.filter(location=location).values_list("upsell_enabled", flat=True)
    return next(iter(row), True)
