from __future__ import annotations

from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

from apps.core.time import business_day
from apps.kitchen import selectors as kitchen
from apps.orders import selectors as orders
from apps.tenancy import selectors as tenancy

from . import services
from .host import rules as host
from .nexus import rules as nexus
from .vault import rules as vault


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
