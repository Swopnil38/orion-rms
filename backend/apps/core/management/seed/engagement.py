"""Demo guests, loyalty, feedback and a win-back draft (GST-02..05, AI-PULSE).

Everything is synthetic. Guests have visit histories, a few regulars have gone quiet so PULSE
proposes a win-back draft, and some answered surveys feed the sentiment summary. The PULSE run
only happens with the fake LLM so seeding never spends API tokens."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.conf import settings
from django.utils import timezone

from apps.accounts.models import User
from apps.core.ids import uuid7
from apps.engagement import campaign_services, selectors, services
from apps.engagement.models import Campaign, Feedback, LoyaltyReward
from apps.guests import services as guests
from apps.intelligence.pulse import rules as pulse

# (name, phone, visits, days since last visit, gap in days, spend per visit, consent, points)
DEMO_GUESTS = [
    ("Grace Hopper", "+15550100001", 9, 6, 10, 9_200, True, 620),
    ("Alan Turing", "+15550100002", 5, 12, 21, 6_400, True, 180),
    ("Katherine Johnson", "+15550100003", 14, 3, 7, 12_800, True, 1_640),
    ("Edsger Dijkstra", "+15550100004", 4, 70, 14, 5_100, True, 90),
    ("Barbara Liskov", "+15550100005", 6, 66, 12, 7_300, True, 210),
    ("Donald Knuth", "+15550100006", 5, 58, 16, 4_800, True, 75),
    ("Linus Reed", "+15550100007", 3, 40, 15, 3_900, False, 0),  # no marketing consent
]
SURVEYS = [
    (5, "Loved the burger and the staff."),
    (5, ""),
    (4, "Great service, a bit loud."),
    (4, "Fries were excellent."),
    (3, "Food was fine, waited long for the check."),
    (2, "Slow kitchen on a quiet night."),
]


def seed_engagement(org: Any, location: Any) -> None:
    now = timezone.now()
    gm = User.objects.filter(email="gm@demo.orion.local").first()
    services.ensure_program(organization=org)
    if not LoyaltyReward.objects.filter(organization=org).exists():
        for name, cost, value, approval in (
            ("$5 off your check", 250, 500, False),
            ("Free dessert", 400, 900, False),
            ("$25 dinner credit", 1_500, 2_500, True),
        ):
            services.save_reward(
                organization=org,
                data={
                    "name": name,
                    "points_cost": cost,
                    "discount_amount": value,
                    "requires_approval": approval,
                },
            )
    for name, phone, visits, last_ago, gap, spend, consent, points in DEMO_GUESTS:
        guest = guests.find_or_create(organization=org, name=name, phone=phone)
        if guest is None or guest.visit_count:
            continue
        guests.update_guest(
            guest=guest,
            data={"marketing_consent": consent, "email": f"{name.split()[0].lower()}@example.com"},
        )
        last = now - timedelta(days=last_ago)
        for i in range(visits):
            guests.record_visit(
                guest_id=guest.id,
                location=location,
                source="check",
                source_id=f"demo-{phone}-{i}",
                visited_at=last - timedelta(days=gap * (visits - 1 - i)),
                covers=2,
                spend=spend,
            )
        if points:
            services.adjust_points(
                organization=org,
                guest_id=guest.id,
                points=points,
                reason="Demo history",
                actor=gm,
            )
    if not Feedback.objects.filter(organization=org).exists():
        for n, (rating, comment) in enumerate(SURVEYS):
            at = now - timedelta(days=2 + n * 3)
            Feedback.objects.create(
                organization=org,
                location=location,
                check_id=uuid7(),
                status="answered",
                send_after=at,
                sent_at=at,
                rating=rating,
                comment=comment,
                answered_at=at,
            )
    segment = campaign_services.save_segment(
        organization=org,
        name="Regulars, not seen in 45 days",
        rules={"min_visits": 3, "not_visited_days": 45},
    )
    if not Campaign.objects.filter(organization=org, source="manual").exists() and gm is not None:
        campaign_services.create_campaign(
            location=location,
            name="We miss you",
            segment_id=segment.id,
            channel="email",
            subject="We saved you a table, {first_name}",
            body="Hi {first_name}, it has been a while. Come and see what is new on the menu.",
            actor=gm,
        )
    if settings.INTEGRATIONS_MODE == "fake" and selectors.settings_for(org) is not None:
        pulse.generate(location, now.date())
