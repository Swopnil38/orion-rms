"""Demo Bistro floor: one room plus patio, two sections, and tonight's reservations."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.utils import timezone

from apps.floor import selectors as floor_selectors
from apps.floor import services as floor

# name, shape, zone, seats max, x, y, section
TABLES: list[tuple[str, str, str, int, int, int, str]] = [
    *[(str(i), "square", "indoor", 2, 60 + (i - 1) * 120, 60, "A") for i in range(1, 5)],
    *[(str(i), "square", "indoor", 4, 60 + (i - 5) * 120, 200, "A") for i in range(5, 9)],
    *[(str(i), "round", "indoor", 6, 60 + (i - 9) * 160, 340, "B") for i in range(9, 12)],
    ("12", "rect", "indoor", 8, 540, 340, "B"),
    *[(f"P{i}", "round", "patio", 4, 60 + (i - 1) * 120, 520, "B") for i in range(1, 5)],
    *[(f"B{i}", "bar", "bar", 1, 700, 60 + (i - 1) * 70, "A") for i in range(1, 7)],
]

BOOKINGS: list[tuple[str, str, int, int, str, str]] = [
    # name, phone, party, hour (local), notes, occasion
    ("Grace Hopper", "+15550100001", 4, 19, "Nut allergy on one guest", "anniversary"),
    ("Alan Turing", "+15550100002", 2, 18, "", ""),
    ("Ada Lovelace", "+15550100003", 6, 20, "High chair needed", "birthday"),
]


def seed_floor(location: Any) -> None:
    if floor_selectors.floor_plans(location).exists():
        return
    sections = {
        "A": floor.save_section(location=location, name="Section A", color_index=2),
        "B": floor.save_section(location=location, name="Section B", color_index=6),
    }
    plan = floor.save_floor_plan(location=location, name="Main room")
    floor.save_layout(
        plan=plan,
        tables=[
            {
                "name": name,
                "shape": shape,
                "zone": zone,
                "seats_min": 1,
                "seats_max": seats,
                "x": x,
                "y": y,
                "width": 120 if shape == "rect" else (56 if shape == "bar" else 80),
                "height": 56 if shape == "bar" else 80,
                "section_id": sections[section].id,
                "reservable": shape != "bar",
            }
            for name, shape, zone, seats, x, y, section in TABLES
        ],
    )
    floor.update_settings(
        location=location,
        data={"max_covers_per_slot": 24, "durations": {"2": 90, "4": 105, "6": 120}},
    )
    tz = ZoneInfo(location.timezone)
    today = timezone.now().astimezone(tz).date()
    for name, phone, party, hour, notes, occasion in BOOKINGS:
        starts = datetime(today.year, today.month, today.day, hour, 0, tzinfo=tz)
        if starts < timezone.now():
            starts += timedelta(days=1)
        floor.create_reservation(
            location=location,
            data={
                "guest_name": name,
                "guest_phone": phone,
                "party_size": party,
                "starts_at": starts,
                "notes": notes,
                "occasion": occasion,
            },
        )
