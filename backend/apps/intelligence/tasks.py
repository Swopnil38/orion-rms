from __future__ import annotations

from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

from apps.core.time import business_day
from apps.tenancy import selectors as tenancy

from . import services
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
