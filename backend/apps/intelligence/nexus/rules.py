"""AI-NEXUS v1 / KDS-07: kitchen pacing from measured cook times (PRD §5.10).

- Cook time per menu item: rolling median of sent→bumped seconds at cooking stations over the
  last ``HISTORY_DAYS``; items with fewer than ``MIN_SAMPLES`` use a per-course default.
- Station load: open tickets, items still to make and estimated minutes of work left. A ticket's
  estimate is its slowest pending item (a ticket's items cook in parallel); the station's work is
  the sum of its tickets' remaining time.
- Late tickets: a ticket will miss its target when its projected finish is after
  ``fired_at + station.red_after`` (the red aging threshold, KDS-03, is the station's target).
- Course pacing: fire the next course so it is ready when guests finish the current one:
  ``fire_at = current course ready + eating time - next course cook time``.

Every number used is in the suggestion's explanation and evidence. Constants are module-level so
they can move to location settings when owners ask for it.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from django.core.cache import cache

from apps.accounts import permissions as perms
from apps.core import realtime
from apps.kitchen import selectors as kitchen
from apps.orders import selectors as orders

from .. import services

MODEL_VERSION = "nexus-rules-v1"
HISTORY_DAYS = 28
MIN_SAMPLES = 3
DEFAULT_COOK_SECONDS = {"starter": 8 * 60, "main": 14 * 60, "dessert": 6 * 60, "drink": 3 * 60}
FALLBACK_COOK_SECONDS = 10 * 60
# How long guests usually spend on a course once it is on the table.
EAT_SECONDS = {"starter": 15 * 60, "main": 30 * 60, "dessert": 15 * 60, "drink": 0}
PACED_COURSES = ("starter", "main", "dessert")  # drinks go out on send, not paced
FIRE_NOW_LEEWAY = timedelta(minutes=1)
FIRE_SUGGESTION_TTL = timedelta(minutes=10)
LATE_ALERT_GRACE = timedelta(minutes=30)
WAITING = ("unsent", "held")


def _minutes(seconds: float) -> int:
    return max(math.ceil(seconds / 60), 0)


def _clock(location: Any, at: datetime) -> str:
    return at.astimezone(ZoneInfo(location.timezone)).strftime("%H:%M")


# --- Cook times --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Estimates:
    measured: dict[UUID, kitchen.CookTime]

    def seconds(self, item_id: UUID | None, course: str) -> int:
        found = self.measured.get(item_id) if item_id else None
        if found is not None and found.samples >= MIN_SAMPLES:
            return found.median_seconds
        return DEFAULT_COOK_SECONDS.get(course, FALLBACK_COOK_SECONDS)

    def basis(self, item_id: UUID | None) -> str:
        found = self.measured.get(item_id) if item_id else None
        if found is not None and found.samples >= MIN_SAMPLES:
            return f"median of {found.samples} recent tickets"
        return "default for the course"


def cook_times(location: Any, now: datetime) -> list[kitchen.CookTime]:
    """Rolling median cook time per menu item (most-cooked first)."""
    rows = kitchen.cook_times(location, since=now - timedelta(days=HISTORY_DAYS))
    return sorted(rows.values(), key=lambda r: (-r.samples, r.name))


def estimates(location: Any, now: datetime) -> Estimates:
    return Estimates(kitchen.cook_times(location, since=now - timedelta(days=HISTORY_DAYS)))


# --- Station load and late tickets -------------------------------------------------------------


@dataclass(frozen=True)
class LateTicket:
    ticket_id: UUID
    station_id: UUID
    station_name: str
    check_id: UUID
    check_number: int
    table_label: str
    fired_at: datetime
    estimated_done_at: datetime
    target_at: datetime

    @property
    def minutes_over(self) -> int:
        return _minutes((self.estimated_done_at - self.target_at).total_seconds())


@dataclass
class StationLoad:
    station_id: UUID
    name: str
    target_minutes: int
    open_tickets: int = 0
    pending_items: int = 0
    work_seconds: int = 0
    late: list[LateTicket] = field(default_factory=list)

    @property
    def estimated_minutes(self) -> int:
        return _minutes(self.work_seconds)


def station_load(location: Any, now: datetime, est: Estimates | None = None) -> list[StationLoad]:
    """Load per cooking station right now (KDS-07 station load display)."""
    est = est or estimates(location, now)
    loads = {
        s.id: StationLoad(station_id=s.id, name=s.name, target_minutes=_minutes(s.red_after))
        for s in kitchen.stations(location)
        if not s.is_expo
    }
    for ticket in kitchen.open_cooking_tickets(location):
        load = loads.get(ticket.station_id)
        pending = ticket.pending_items  # type: ignore[attr-defined]
        if load is None or not pending:
            continue
        estimate = max(est.seconds(i.menu_item_id, i.course) for i in pending)
        done_at = max(ticket.fired_at + timedelta(seconds=estimate), now)
        load.open_tickets += 1
        load.pending_items += sum(i.quantity for i in pending)
        load.work_seconds += int((done_at - now).total_seconds())
        target_at = ticket.fired_at + timedelta(seconds=ticket.station.red_after)
        if done_at > target_at:
            load.late.append(
                LateTicket(
                    ticket_id=ticket.id,
                    station_id=ticket.station_id,
                    station_name=ticket.station.name,
                    check_id=ticket.check_ref_id,
                    check_number=ticket.check_number,
                    table_label=ticket.table_label,
                    fired_at=ticket.fired_at,
                    estimated_done_at=done_at,
                    target_at=target_at,
                )
            )
    return list(loads.values())


def late_key(ticket_id: UUID | str) -> str:
    return f"nexus:late:{ticket_id}"


def late_ticket_alerts(location: Any, loads: list[StationLoad]) -> int:
    """``nexus.ticket_late``: one warning per ticket projected to miss its target."""
    made = 0
    keep: set[str] = set()
    for load in loads:
        for late in load.late:
            keep.add(late_key(late.ticket_id))
            where = f"table {late.table_label}" if late.table_label else f"#{late.check_number}"
            made += bool(
                services.recommend(
                    location=location,
                    domain="nexus",
                    kind="nexus.ticket_late",
                    severity="warning",
                    title=f"{load.name}: check #{late.check_number} ({where}) will miss its "
                    f"{load.target_minutes} min target",
                    explanation=(
                        f"Fired at {_clock(location, late.fired_at)}; the slowest item still "
                        f"cooking puts it at {_clock(location, late.estimated_done_at)}, "
                        f"{late.minutes_over} min past the {load.target_minutes} min target "
                        f"({_clock(location, late.target_at)}). {load.name} has "
                        f"{load.open_tickets} open tickets and about {load.estimated_minutes} min "
                        "of work. Consider pushing it or moving help to the station."
                    ),
                    evidence={
                        "ticket_id": str(late.ticket_id),
                        "station_id": str(late.station_id),
                        "check_id": str(late.check_id),
                        "fired_at": late.fired_at.isoformat(),
                        "estimated_done_at": late.estimated_done_at.isoformat(),
                        "target_at": late.target_at.isoformat(),
                        "station_open_tickets": load.open_tickets,
                        "station_work_minutes": load.estimated_minutes,
                        "rule": "slowest pending item's median cook time > station red threshold",
                    },
                    view_permission=perms.KITCHEN_VIEW,
                    model_version=MODEL_VERSION,
                    dedupe_key=late_key(late.ticket_id),
                    expires_at=late.target_at + LATE_ALERT_GRACE,
                )
            )
    services.expire_resolved(location=location, kind="nexus.ticket_late", keep=keep)
    return made


def broadcast_load_if_changed(location: Any, loads: list[StationLoad]) -> bool:
    """Push the load summary on the kitchen topic when it differs from the last one sent."""
    summary = [
        {
            "station_id": str(x.station_id),
            "open_tickets": x.open_tickets,
            "pending_items": x.pending_items,
            "estimated_minutes": x.estimated_minutes,
            "late_tickets": len(x.late),
        }
        for x in loads
    ]
    digest = hashlib.sha256(json.dumps(summary, sort_keys=True).encode()).hexdigest()
    key = f"nexus-load:{location.id}"
    if cache.get(key) == digest:
        return False
    cache.set(key, digest, timeout=3600)
    realtime.broadcast(location.id, "kitchen", "load.changed", {"stations": summary})
    return True


# --- Course pacing -----------------------------------------------------------------------------


@dataclass(frozen=True)
class PacingSuggestion:
    check_id: UUID
    check_number: int
    table_label: str
    course: str  # the course to fire next
    after_course: str  # the course in flight
    current_ready_at: datetime
    eat_seconds: int
    next_cook_seconds: int
    fire_at: datetime  # never earlier than now
    due: bool  # fire now
    items: int
    explanation: str


def _suggest_for_check(
    location: Any, check: Any, now: datetime, est: Estimates
) -> PacingSuggestion | None:
    items = [i for i in check.items.all() if i.status in ("unsent", "held", "sent")]
    sent = [c for c in PACED_COURSES if any(i.course == c and i.status == "sent" for i in items)]
    if not sent:
        return None  # nothing in flight yet: the server fires the first course
    current = sent[-1]
    later = PACED_COURSES[PACED_COURSES.index(current) + 1 :]
    waiting_course = next(
        (c for c in later if any(i.course == c and i.status in WAITING for i in items)), None
    )
    if waiting_course is None:
        return None
    waiting = [i for i in items if i.course == waiting_course and i.status in WAITING]
    if any(i.fire_at is not None for i in waiting):
        return None  # the server already set a fire-at time for it
    in_flight = [i for i in items if i.course == current and i.status == "sent"]
    # A made item is done at made_at; one still cooking at sent + its cook time (not before now).
    ready_at = max(
        i.made_at
        if i.made_at is not None
        else max(i.sent_at + timedelta(seconds=est.seconds(i.item_id, i.course)), now)
        for i in in_flight
    )
    all_made = all(i.made_at is not None for i in in_flight)
    eat = EAT_SECONDS.get(current, 0)
    slowest = max(waiting, key=lambda i: est.seconds(i.item_id, i.course))
    cook = est.seconds(slowest.item_id, slowest.course)
    raw_fire_at = ready_at + timedelta(seconds=eat) - timedelta(seconds=cook)
    due = raw_fire_at <= now + FIRE_NOW_LEEWAY
    fire_at = max(raw_fire_at, now)
    where = f"Table {check.table_label}" if check.table_label else f"Check #{check.number}"
    explanation = (
        f"{where}: {current}s {'were' if all_made else 'should be'} ready at "
        f"{_clock(location, ready_at)} and guests usually take {_minutes(eat)} min over them. "
        f"The slowest {waiting_course} ({slowest.name}) takes about {_minutes(cook)} min "
        f"({est.basis(slowest.item_id)}). "
        + (
            f"Fire {waiting_course}s now."
            if due
            else f"Fire {waiting_course}s at {_clock(location, fire_at)}."
        )
    )
    return PacingSuggestion(
        check_id=check.id,
        check_number=check.number,
        table_label=check.table_label,
        course=waiting_course,
        after_course=current,
        current_ready_at=ready_at,
        eat_seconds=eat,
        next_cook_seconds=cook,
        fire_at=fire_at,
        due=due,
        items=sum(i.quantity for i in waiting),
        explanation=explanation,
    )


def pacing(
    location: Any,
    now: datetime,
    est: Estimates | None = None,
    *,
    check_id: UUID | str | None = None,
) -> list[PacingSuggestion]:
    """When to fire each open check's next course (soonest first)."""
    est = est or estimates(location, now)
    qs = orders.open_checks(location)
    if check_id is not None:
        qs = qs.filter(pk=check_id)
    out = [s for c in qs if (s := _suggest_for_check(location, c, now, est)) is not None]
    return sorted(out, key=lambda s: s.fire_at)


def fire_key(check_id: UUID | str, course: str) -> str:
    return f"nexus:fire:{check_id}:{course}"


def fire_course_recommendations(
    location: Any, suggestions: list[PacingSuggestion], now: datetime
) -> int:
    """``nexus.fire_course``: approvable "fire now" suggestions with a short expiry."""
    made = 0
    keep: set[str] = set()
    for s in suggestions:
        if not s.due:
            continue
        key = fire_key(s.check_id, s.course)
        keep.add(key)
        where = f"table {s.table_label}" if s.table_label else f"check #{s.check_number}"
        made += bool(
            services.recommend(
                location=location,
                domain="nexus",
                kind="nexus.fire_course",
                severity="info",
                title=f"Fire {s.course}s for {where}",
                explanation=s.explanation,
                evidence={
                    "check_id": str(s.check_id),
                    "after_course": s.after_course,
                    "current_ready_at": s.current_ready_at.isoformat(),
                    "eat_seconds": s.eat_seconds,
                    "next_cook_seconds": s.next_cook_seconds,
                    "rule": "fire when ready_at + eating time - next cook time <= now",
                },
                payload={"check_id": str(s.check_id), "course": s.course},
                view_permission=perms.ORDERS_CREATE,
                model_version=MODEL_VERSION,
                dedupe_key=key,
                expires_at=now + FIRE_SUGGESTION_TTL,
            )
        )
    services.expire_resolved(location=location, kind="nexus.fire_course", keep=keep)
    return made


def generate(location: Any, now: datetime) -> int:
    """The every-minute NEXUS pass for one location. Returns recommendations raised."""
    est = estimates(location, now)
    loads = station_load(location, now, est)
    made = late_ticket_alerts(location, loads)
    made += fire_course_recommendations(location, pacing(location, now, est), now)
    broadcast_load_if_changed(location, loads)
    return made
