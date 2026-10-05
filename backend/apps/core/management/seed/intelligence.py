"""Demo intelligence: eight weeks of trading history so ATLAS and VANGUARD have something to say.

History is synthetic (demo only). Afterwards the nightly jobs are run once, so the Demo Bistro
alerts feed shows a forecast-driven suggested purchase order, a draft schedule for next week
and a staffing warning."""

from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.utils import timezone

from apps.accounts import selectors as accounts
from apps.core.time import business_day
from apps.intelligence import atlas
from apps.intelligence.sage import engineering as sage
from apps.intelligence.vanguard import schedule as vanguard
from apps.menu import services as menu
from apps.menu.models import Item
from apps.orders.models import Check, OrderItem

HOURS = {12: 8, 13: 10, 18: 14, 19: 24, 20: 22, 21: 12}  # covers by opening hour, midweek
WEEKEND_FACTOR = {4: 1.4, 5: 1.7, 6: 1.1}  # Fri, Sat, Sun busier


def _history(org: Any, location: Any, today: date) -> None:
    tz = ZoneInfo(location.timezone)
    items = list(Item.objects.filter(organization=org, is_active=True).order_by("name")[:4])
    members = accounts.staff_at_location(location)
    server = next((m.user for m in members if "server" in m.roles), None)
    if not items or server is None:
        return
    for back in range(1, 57):
        day = today - timedelta(days=back)
        if day.weekday() == 0 or Check.objects.filter(location=location, business_day=day).exists():
            continue  # closed Mondays; never overwrite real data
        factor = WEEKEND_FACTOR.get(day.weekday(), 1.0)
        for number, (hour, covers) in enumerate(HOURS.items(), start=1):
            guests = max(round(covers * factor), 1)
            subtotal = sum(int(i.price) for i in items[:2]) * guests // 2
            check = Check.objects.create(
                organization=org,
                location=location,
                number=number,
                business_day=day,
                status="closed",
                server=server,
                covers=guests,
                opened_at=datetime.combine(day, time(hour, 10), tz),
                subtotal=subtotal,
                total=subtotal,
            )
            for n, item in enumerate(items):
                OrderItem.objects.create(
                    organization=org,
                    check_ref=check,
                    item=item,
                    name=item.name,
                    quantity=max(guests // (2 + n), 1),
                    course="main",
                    station="grill",
                    status="sent",
                    unit_price=item.price,
                )


def seed_intelligence(org: Any, location: Any) -> None:
    today = business_day(location, timezone.now())
    if not Check.objects.filter(location=location, business_day__lt=today).exists():
        _history(org, location, today)
    atlas.generate(location, today)
    vanguard.staffing_warnings(location, today)
    _sage(org, location, today)
    next_week = today - timedelta(days=today.weekday()) + timedelta(days=7)
    vanguard.generate_draft_schedule(location, next_week)


def _sage(org: Any, location: Any, today: date) -> None:
    """MNU-06 demo: a happy-hour price on the calamari leaves it popular but thin, so AI-SAGE
    suggests a bounded price rise. POS-10 upsell pairs come from the same history."""
    calamari = Item.objects.filter(organization=org, name="Crispy calamari").first()
    if calamari is not None and not calamari.location_settings.filter(location=location).exists():
        menu.set_location_price(item=calamari, location=location, price=1000)
    sage.generate(location, today)
