from __future__ import annotations

import logging
from datetime import timedelta

from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

from apps.core.time import business_day
from apps.kitchen import selectors as kitchen
from apps.orders import selectors as orders
from apps.tenancy import selectors as tenancy

from . import atlas, selectors, services
from .atlas import forecast
from .host import rules as host
from .nexus import rules as nexus
from .pulse import rules as pulse
from .sage import engineering as sage
from .vanguard import schedule as vanguard
from .vault import rules as vault

logger = logging.getLogger(__name__)


@shared_task(acks_late=True)
def run_daily_rules() -> int:
    """Run the once-a-day intelligence rules for each location after its day closes.

    Safe to run often: guarded per location and day, and every flag is deduplicated."""
    made = 0
    now = timezone.now()
    for location in tenancy.all_locations():
        today = business_day(location, now)
        if not cache.add(f"intel-daily:{location.id}:{today.isoformat()}", 1, timeout=3 * 86400):
            continue
        made += vault.generate(location, today)
    return made


@shared_task(acks_late=True)
def run_atlas() -> int:
    """Nightly ATLAS (forecast, prep list, suggested POs) and VANGUARD staffing warnings, once
    per location and business day. A failing location is logged and retried on the next run."""
    made = 0
    now = timezone.now()
    for location in tenancy.all_locations():
        today = business_day(location, now)
        key = f"atlas-daily:{location.id}:{today.isoformat()}"
        if not cache.add(key, 1, timeout=3 * 86400):
            continue
        try:
            made += atlas.generate(location, today)
            made += vanguard.staffing_warnings(location, today)
            made += sage.generate(location, today)
        except Exception:
            cache.delete(key)
            logger.exception("atlas run failed", extra={"location_id": str(location.id)})
    return made


@shared_task(acks_late=True)
def run_pulse() -> int:
    """Win-back drafts and the feedback sentiment summary, once per location and ISO week (the
    recommendations are weekly; a failed location is retried on the next run)."""
    made = 0
    now = timezone.now()
    for location in tenancy.all_locations():
        today = business_day(location, now)
        key = f"pulse-week:{location.id}:{today.isocalendar()[0]}-{today.isocalendar()[1]}"
        if not cache.add(key, 1, timeout=8 * 86400):
            continue
        try:
            made += pulse.generate(location, today)
        except Exception:
            cache.delete(key)
            logger.exception("pulse run failed", extra={"location_id": str(location.id)})
    return made


@shared_task(acks_late=True)
def run_weekly_schedule() -> int:
    """Draft next week's schedule once per location and week (VANGUARD, STF-07)."""
    made = 0
    now = timezone.now()
    for location in tenancy.all_locations():
        today = business_day(location, now)
        next_week = today - timedelta(days=today.weekday()) + timedelta(days=7)
        key = f"vanguard-week:{location.id}:{next_week.isoformat()}"
        if not cache.add(key, 1, timeout=8 * 86400):
            continue
        try:
            if not selectors.forecast_rows(
                location,
                subject="covers",
                days=[next_week + timedelta(days=i) for i in range(7)],
                model_version=forecast.MODEL_VERSION,
            ).exists():
                forecast.generate_forecasts(location, today)
            made += vanguard.generate_draft_schedule(location, next_week)
        except Exception:
            cache.delete(key)
            logger.exception("draft schedule failed", extra={"location_id": str(location.id)})
    return made


@shared_task(acks_late=True)
def expire_recommendations() -> int:
    return services.expire_due()


@shared_task(acks_late=True)
def run_live_rules() -> int:
    """Every minute: NEXUS pacing and late-ticket alerts where the kitchen is busy, and every
    15 minutes HOST no-show alerts for today's bookings.

    Guarded per location and minute (or quarter hour), and every alert is deduplicated, so a
    duplicate or overlapping run does nothing new."""
    made = 0
    now = timezone.now()
    minute = now.strftime("%Y%m%d%H%M")
    busy = kitchen.location_ids_with_open_tickets() | orders.location_ids_with_waiting_courses()
    for location_id in busy:
        location = tenancy.get_location(location_id)
        if location is None or not cache.add(f"intel-nexus:{location_id}:{minute}", 1, 120):
            continue
        made += nexus.generate(location, now)
    quarter = f"{now:%Y%m%d%H}{now.minute // 15}"
    for location in tenancy.all_locations():
        if cache.add(f"intel-host:{location.id}:{quarter}", 1, 1800):
            made += host.generate(location, now)
    return made
