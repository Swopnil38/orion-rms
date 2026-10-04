"""AI-HOST v1: front-of-house intelligence (PRD §5.10).

- Predicted table turn: median minutes from seated to left over the last ``HISTORY_DAYS``, by
  party-size bucket and daypart; falls back to the bucket across dayparts, then to the
  location's reservation duration for that party size (FOH-03 settings).
- Table suggestion: tables that seat the party, are free now and are not held for a booking
  before the party's predicted turn ends, ranked by fit (spare seats), section balance (covers
  already seated in the section) and whether the table needs cleaning first.
- Waitlist ETA: parties in queue order take the fitting table that frees up first, given the
  predicted turns of seated tables and upcoming reservation holds.
- No-show risk: a documented, rule-based score from the guest's history and the booking's lead
  time (``RISK_WEIGHTS``). High-risk large parties today raise an info alert for the host.
"""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from apps.accounts import permissions as perms
from apps.core.time import business_day
from apps.floor import selectors as floor
from apps.floor import services as floor_services

from .. import services

MODEL_VERSION = "host-rules-v1"
HISTORY_DAYS = 56
MIN_SEATINGS = 5
CLEANING_MINUTES = 5
LOOKAHEAD = timedelta(hours=12)


def _minutes(seconds: float) -> int:
    return max(math.ceil(seconds / 60), 0)


def _clock(location: Any, at: datetime) -> str:
    return at.astimezone(ZoneInfo(location.timezone)).strftime("%H:%M")


# --- Predicted turn ----------------------------------------------------------------------------


def party_bucket(size: int) -> str:
    if size <= 2:
        return "1-2"
    if size <= 4:
        return "3-4"
    if size <= 6:
        return "5-6"
    return "7+"


def daypart(location: Any, at: datetime) -> str:
    hour = at.astimezone(ZoneInfo(location.timezone)).hour
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 16:
        return "lunch"
    return "dinner"


@dataclass(frozen=True)
class Turn:
    minutes: int
    samples: int
    basis: str  # "party_daypart" | "party" | "default"

    def describe(self) -> str:
        if self.basis == "default":
            return "the reservation default (not enough history yet)"
        scope = "at this time of day" if self.basis == "party_daypart" else "across the day"
        return f"median of {self.samples} recent parties this size {scope}"


@dataclass
class TurnModel:
    location: Any
    by_party_daypart: dict[tuple[str, str], list[float]]
    by_party: dict[str, list[float]]
    settings: Any

    def predict(self, party_size: int, at: datetime) -> Turn:
        bucket = party_bucket(party_size)
        rows = self.by_party_daypart.get((bucket, daypart(self.location, at)), [])
        if len(rows) >= MIN_SEATINGS:
            return Turn(round(statistics.median(rows)), len(rows), "party_daypart")
        rows = self.by_party.get(bucket, [])
        if len(rows) >= MIN_SEATINGS:
            return Turn(round(statistics.median(rows)), len(rows), "party")
        return Turn(floor_services.duration_for(self.settings, party_size), 0, "default")


def turn_model(location: Any, now: datetime) -> TurnModel:
    by_pd: dict[tuple[str, str], list[float]] = defaultdict(list)
    by_p: dict[str, list[float]] = defaultdict(list)
    for covers, seated_at, ended_at in floor.finished_seatings(
        location, since=now - timedelta(days=HISTORY_DAYS)
    ):
        minutes = (ended_at - seated_at).total_seconds() / 60
        if minutes <= 0:
            continue
        bucket = party_bucket(covers)
        by_pd[(bucket, daypart(location, seated_at))].append(minutes)
        by_p[bucket].append(minutes)
    return TurnModel(location, by_pd, by_p, floor_services.settings_for(location))


BUCKET_SIZES = {"1-2": 2, "3-4": 4, "5-6": 6, "7+": 8}
DAYPART_HOURS = {"breakfast": 9, "lunch": 13, "dinner": 19}


@dataclass(frozen=True)
class TurnRow:
    party: str
    daypart: str
    minutes: int
    samples: int
    basis: str


def turn_table(location: Any, now: datetime) -> list[TurnRow]:
    """Predicted turn for every party bucket and daypart (what the host stand quotes from)."""
    model = turn_model(location, now)
    tz = ZoneInfo(location.timezone)
    local = now.astimezone(tz)
    rows = []
    for bucket, size in BUCKET_SIZES.items():
        for part, hour in DAYPART_HOURS.items():
            at = local.replace(hour=hour, minute=0, second=0, microsecond=0)
            t = model.predict(size, at)
            rows.append(TurnRow(bucket, part, t.minutes, t.samples, t.basis))
    return rows


# --- Floor snapshot shared by suggestions and ETAs ---------------------------------------------


@dataclass
class FloorSnapshot:
    tables: list[Any]
    seating_by_table: dict[UUID, Any]
    section_covers: dict[UUID | None, int]
    section_names: dict[UUID | None, str]
    holds_by_table: dict[UUID, list[tuple[datetime, datetime]]] = field(default_factory=dict)


def snapshot(location: Any, now: datetime) -> FloorSnapshot:
    tables = list(floor.tables(location).select_related("section"))
    seating_by_table: dict[UUID, Any] = {}
    section_covers: dict[UUID | None, int] = defaultdict(int)
    for s in floor.active_seatings(location):
        sections = set()
        for t in s.tables.all():
            seating_by_table[t.id] = s
            sections.add(t.section_id)
        for section_id in sections:
            section_covers[section_id] += s.covers
    names: dict[UUID | None, str] = {None: ""}
    for section in floor.sections(location):
        names[section.id] = section.name
        section_covers.setdefault(section.id, 0)
    holds: dict[UUID, list[tuple[datetime, datetime]]] = defaultdict(list)
    for h in floor.upcoming_holds(location, now, now + LOOKAHEAD):
        holds[h.table_id].append((h.period.lower, h.period.upper))
    return FloorSnapshot(tables, seating_by_table, dict(section_covers), names, dict(holds))


def _fits(table: Any, party_size: int) -> bool:
    return bool(table.seats_min <= party_size <= table.seats_max)


# --- Table suggestion --------------------------------------------------------------------------


@dataclass(frozen=True)
class TableSuggestion:
    table_id: UUID
    name: str
    section_id: UUID | None
    section_name: str
    seats_min: int
    seats_max: int
    score: int  # 0..100, higher is better
    free_until: datetime | None  # next booking on this table, if any within 12 h
    reasons: list[str]


@dataclass(frozen=True)
class Suggestions:
    party_size: int
    turn: Turn
    tables: list[TableSuggestion]
    message: str


FIT_PENALTY_PER_SPARE_SEAT = 15
BALANCE_PENALTY_PER_COVER = 2
CLEANING_PENALTY = 10


def suggest_tables(location: Any, party_size: int, now: datetime) -> Suggestions:
    model = turn_model(location, now)
    turn = model.predict(party_size, now)
    snap = snapshot(location, now)
    fitting = [t for t in snap.tables if _fits(t, party_size)]
    if not fitting:
        return Suggestions(party_size, turn, [], f"No table seats a party of {party_size}.")
    busy_until = now + timedelta(minutes=turn.minutes)
    least = min(snap.section_covers.values(), default=0)
    out = []
    for t in fitting:
        if t.id in snap.seating_by_table:
            continue
        holds = sorted(snap.holds_by_table.get(t.id, []))
        if any(start < busy_until for start, _ in holds):
            continue  # held for a booking before this party would leave
        spare = t.seats_max - party_size
        covers = snap.section_covers.get(t.section_id, 0)
        reasons = [
            f"Seats {t.seats_min}–{t.seats_max}: "
            + ("a perfect fit." if spare == 0 else f"{spare} spare seat{'s' if spare > 1 else ''}.")
        ]
        section = snap.section_names.get(t.section_id, "")
        if section:
            reasons.append(
                f"{section} has {covers} covers seated"
                + (" (the lightest section)." if covers == least else f" (lightest: {least}).")
            )
        score = (
            100
            - FIT_PENALTY_PER_SPARE_SEAT * spare
            - BALANCE_PENALTY_PER_COVER * max(covers - least, 0)
        )
        if t.needs_cleaning:
            score -= CLEANING_PENALTY
            reasons.append("Needs cleaning first.")
        free_until = holds[0][0] if holds else None
        reasons.append(
            f"Free until a booking at {_clock(location, free_until)}; they'd need about "
            f"{turn.minutes} min."
            if free_until
            else "No booking on it in the next 12 hours."
        )
        out.append(
            TableSuggestion(
                table_id=t.id,
                name=t.name,
                section_id=t.section_id,
                section_name=section,
                seats_min=t.seats_min,
                seats_max=t.seats_max,
                score=max(score, 0),
                free_until=free_until,
                reasons=reasons,
            )
        )
    out.sort(key=lambda s: (-s.score, s.seats_max, s.name))
    message = "" if out else f"Every table for {party_size} is seated or held for a booking."
    return Suggestions(party_size, turn, out, message)


# --- Waitlist ETA ------------------------------------------------------------------------------


@dataclass(frozen=True)
class WaitEta:
    entry_id: UUID
    party_size: int
    position: int
    status: str
    quoted_minutes: int
    waited_minutes: int
    eta_minutes: int | None  # None when no table can ever seat the party
    eta_at: datetime | None
    table_id: UUID | None
    table_name: str
    explanation: str


def _start_after_holds(
    start: datetime, minutes: int, holds: list[tuple[datetime, datetime]]
) -> datetime:
    """Earliest start at or after ``start`` that does not overlap a booking hold."""
    for hold_start, hold_end in sorted(holds):
        if hold_start < start + timedelta(minutes=minutes) and hold_end > start:
            start = hold_end
    return start


def waitlist_eta(location: Any, now: datetime) -> list[WaitEta]:
    """ETA for each waiting party from live turns (FOH-04 + AI-HOST)."""
    model = turn_model(location, now)
    snap = snapshot(location, now)
    free_at: dict[UUID, datetime] = {}
    why: dict[UUID, str] = {}
    for t in snap.tables:
        seating = snap.seating_by_table.get(t.id)
        if seating is not None:
            turn = model.predict(seating.covers, seating.seated_at)
            leaves = seating.seated_at + timedelta(minutes=turn.minutes)
            free_at[t.id] = max(leaves, now)
            why[t.id] = (
                f"party of {seating.covers} seated at {_clock(location, seating.seated_at)}, "
                f"usually stays {turn.minutes} min ({turn.describe()})"
            )
        elif t.needs_cleaning:
            free_at[t.id] = now + timedelta(minutes=CLEANING_MINUTES)
            why[t.id] = "needs cleaning"
        else:
            free_at[t.id] = now
            why[t.id] = "free now"
    out = []
    for position, entry in enumerate(floor.waitlist(location), start=1):
        waited = _minutes((now - entry.created_at).total_seconds())
        party_turn = model.predict(entry.party_size, now)
        best: tuple[datetime, Any] | None = None
        for t in snap.tables:
            if not _fits(t, entry.party_size):
                continue
            start = _start_after_holds(
                free_at[t.id], party_turn.minutes, snap.holds_by_table.get(t.id, [])
            )
            if best is None or (start, t.seats_max) < (best[0], best[1].seats_max):
                best = (start, t)
        if best is None:
            out.append(
                WaitEta(
                    entry.id,
                    entry.party_size,
                    position,
                    entry.status,
                    entry.quoted_minutes,
                    waited,
                    None,
                    None,
                    None,
                    "",
                    f"No table seats a party of {entry.party_size}.",
                )
            )
            continue
        start, table = best
        held = start > free_at[table.id]
        free_at[table.id] = start + timedelta(minutes=party_turn.minutes)
        eta = _minutes((start - now).total_seconds())
        explanation = f"Table {table.name}: {why[table.id]}" + (
            "; then held for a booking." if held else "."
        )
        why[table.id] = (
            f"waiting party of {entry.party_size} goes there first, "
            f"about {party_turn.minutes} min ({party_turn.describe()})"
        )
        out.append(
            WaitEta(
                entry.id,
                entry.party_size,
                position,
                entry.status,
                entry.quoted_minutes,
                waited,
                eta,
                start,
                table.id,
                table.name,
                explanation,
            )
        )
    return out


# --- No-show risk ------------------------------------------------------------------------------

# Points added to a base score, clamped to 0..100. Documented in the decisions log.
RISK_BASE = 10
RISK_WEIGHTS = {
    "past_no_show": 25,  # per past no-show, up to 2
    "past_cancellation": 8,  # per past cancellation, up to 2
    "past_visit": -5,  # per past visit, up to 4
    "first_time": 10,  # no visits and no booking history
    "lead_over_14_days": 15,
    "lead_3_to_14_days": 5,
    "lead_under_3_hours": -5,
    "large_party": 5,  # party of LARGE_PARTY or more
    "confirmed": -15,
}
RISK_CAPS = {"past_no_show": 2, "past_cancellation": 2, "past_visit": 4}
LARGE_PARTY = 6
HIGH_RISK = 60
MEDIUM_RISK = 35


@dataclass(frozen=True)
class RiskFactor:
    factor: str
    points: int
    detail: str


@dataclass(frozen=True)
class NoShowRisk:
    reservation_id: UUID
    party_size: int
    starts_at: datetime
    status: str
    score: int
    level: str
    reasons: list[RiskFactor]


def _risk(reservation: Any, history: dict[str, int]) -> NoShowRisk:
    guest = reservation.guest
    reasons: list[RiskFactor] = []

    def add(factor: str, count: int, detail: str) -> None:
        n = min(count, RISK_CAPS.get(factor, 1))
        if n > 0:
            reasons.append(RiskFactor(factor, RISK_WEIGHTS[factor] * n, detail))

    no_shows = max(int(guest.no_show_count), history.get("no_show", 0))
    cancels = history.get("canceled", 0)
    visits = int(guest.visit_count)
    add("past_no_show", no_shows, f"{no_shows} past no-show{'s' if no_shows != 1 else ''}")
    add(
        "past_cancellation",
        cancels,
        f"{cancels} past cancellation{'s' if cancels != 1 else ''}",
    )
    add("past_visit", visits, f"{visits} past visit{'s' if visits != 1 else ''}")
    if visits == 0 and not history:
        add("first_time", 1, "First booking with us")
    lead = reservation.starts_at - reservation.created_at
    days = lead.total_seconds() / 86400
    if days >= 14:
        add("lead_over_14_days", 1, f"Booked {int(days)} days ahead")
    elif days >= 3:
        add("lead_3_to_14_days", 1, f"Booked {int(days)} days ahead")
    elif lead < timedelta(hours=3):
        add("lead_under_3_hours", 1, "Booked within 3 hours of arriving")
    if reservation.party_size >= LARGE_PARTY:
        add("large_party", 1, f"Party of {reservation.party_size}")
    if reservation.status == "confirmed":
        add("confirmed", 1, "Guest confirmed")
    score = min(max(RISK_BASE + sum(r.points for r in reasons), 0), 100)
    level = "high" if score >= HIGH_RISK else "medium" if score >= MEDIUM_RISK else "low"
    return NoShowRisk(
        reservation.id,
        reservation.party_size,
        reservation.starts_at,
        reservation.status,
        score,
        level,
        reasons,
    )


def no_show_risk(location: Any, reservations: list[Any]) -> list[NoShowRisk]:
    """Score each reservation; guest history is read once for all of them."""
    if not reservations:
        return []
    before = min(r.starts_at for r in reservations)
    history = floor.reservation_history(
        location.organization, list({r.guest_id for r in reservations}), before=before
    )
    return [_risk(r, history.get(r.guest_id, {})) for r in reservations]


def no_show_key(reservation_id: UUID | str) -> str:
    return f"host:noshow:{reservation_id}"


def no_show_alerts(location: Any, reservations: list[Any], now: datetime) -> int:
    """Info alert for today's large parties with a high no-show risk."""
    made = 0
    for risk in no_show_risk(location, [r for r in reservations if r.starts_at > now]):
        if risk.score < HIGH_RISK or risk.party_size < LARGE_PARTY:
            continue
        why = "; ".join(f"{r.detail} ({r.points:+d})" for r in risk.reasons)
        made += bool(
            services.recommend(
                location=location,
                domain="host",
                kind="host.no_show_risk",
                severity="info",
                title=f"Party of {risk.party_size} at {_clock(location, risk.starts_at)} has a "
                f"{risk.score}/100 no-show risk",
                explanation=(
                    f"Score {risk.score} = base {RISK_BASE} + {why}. Consider calling to "
                    "confirm, or plan the tables if they don't come."
                ),
                evidence={
                    "reservation_id": str(risk.reservation_id),
                    "score": risk.score,
                    "factors": {r.factor: r.points for r in risk.reasons},
                    "rule": f"score >= {HIGH_RISK} and party >= {LARGE_PARTY}",
                },
                view_permission=perms.FLOOR_MANAGE_RESERVATIONS,
                model_version=MODEL_VERSION,
                confidence_bp=risk.score * 100,
                dedupe_key=no_show_key(risk.reservation_id),
                expires_at=risk.starts_at + timedelta(hours=1),
            )
        )
    return made


def on_reservation_changed(location: Any, reservation_id: UUID, now: datetime) -> int:
    """Score a booking for today as soon as it is made; drop the alert once it's settled."""
    reservation = floor.get_reservation(location, reservation_id)
    if reservation.status not in ("booked", "confirmed"):
        services.expire_resolved(location=location, dedupe_keys=[no_show_key(reservation.id)])
        return 0
    if business_day(location, reservation.starts_at) != business_day(location, now):
        return 0
    return no_show_alerts(location, [reservation], now)


def generate(location: Any, now: datetime) -> int:
    """Today's no-show alerts (run every 15 minutes; deduplicated per reservation)."""
    today = business_day(location, now)
    return no_show_alerts(location, floor.active_reservations_for_day(location, today), now)
