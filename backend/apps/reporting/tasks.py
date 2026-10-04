from __future__ import annotations

from datetime import timedelta

from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

from apps.accounts import selectors as accounts
from apps.core.time import business_day
from apps.integrations.email import Attachment
from apps.notifications import services as notifications
from apps.tenancy import selectors as tenancy

from . import exports, selectors

EOD_RECIPIENT_ROLES = {"owner", "gm"}


@shared_task(acks_late=True)
def send_eod_reports() -> int:
    """Email yesterday's EOD (PDF) to owners and GMs once each location's day has ended.

    Safe to run often: each email is deduplicated per location, day and address."""
    sent = 0
    now = timezone.now()
    for location in tenancy.all_locations():
        day = business_day(location, now) - timedelta(days=1)
        if not cache.add(f"eod-sent:{location.id}:{day.isoformat()}", 1, timeout=3 * 86400):
            continue  # already handled (emails are also deduplicated per address)
        report = None
        for member in accounts.staff_at_location(location):
            if not (member.roles & EOD_RECIPIENT_ROLES):
                continue
            report = report or selectors.end_of_day(location, day)
            message = notifications.send_email(
                organization_id=location.organization_id,
                location_id=location.id,
                to=member.user.email,
                subject=f"End of day {day.isoformat()}: {location.name}",
                body=exports.eod_csv(report, "summary"),
                kind="eod_report",
                dedupe_key=f"eod:{location.id}:{day.isoformat()}:{member.user.email.lower()}",
                attachment=Attachment(
                    f"eod-{day.isoformat()}.pdf", exports.eod_pdf(report), "application/pdf"
                ),
            )
            sent += message is not None
    return sent
