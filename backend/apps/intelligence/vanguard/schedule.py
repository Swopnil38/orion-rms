"""AI-VANGUARD v1 (STF-07, PRD §5.10): draft a week's schedule from forecast covers × labor
standards, and warn when a published schedule is short of forecast need.

Need: for each day and daypart in the location's labor standards, the busiest forecast hour's
covers ÷ the role's covers per hour, rounded up, and at least the role's minimum staff. A
daypart with no forecast covers is treated as closed and gets no shifts.

Draft: shifts already in the week (assigned or open) count towards need first. Each remaining
slot goes to the eligible person with the fewest hours that week so far. Eligible means the
hard constraints all hold: they hold the role; it is inside their availability (when they set
any); no approved time off that day; no overlapping shift; at least the location's minimum rest
from shifts on other days; the week stays within the weekly overtime threshold; and they hold
the role's required certification, unexpired. Slots nobody can take become open shifts, and the
explanation says why. The result is one ``vanguard.draft_schedule`` recommendation; approving it
creates draft shifts only. Publishing stays a separate, human step.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from apps.accounts import permissions as perms
from apps.core import errors
from apps.staff import selectors as staff
from apps.staff import services as staff_services

from .. import selectors, services
from ..atlas.forecast import MODEL_VERSION as FORECAST_VERSION
from ..registry import register

MODEL_VERSION = "vanguard-standards-v1"
UNDERSTAFFED_BP = 2000  # warn at 20 % or more below forecast need
DRAFT_NOTE = "Drafted by ORION from forecast"


@dataclass(frozen=True)
class Daypart:
    name: str
    start: time
    end: time

    def hours(self) -> list[int]:
        return list(range(self.start.hour, self.end.hour + (1 if self.end.minute else 0)))


@dataclass
class Need:
    day: date
    daypart: Daypart
    role: str
    headcount: int
    peak_covers: Decimal
    covers_per_hour: int
    starts_at: datetime
    ends_at: datetime

    @property
    def minutes(self) -> int:
        return int((self.ends_at - self.starts_at).total_seconds() // 60)


def _standards(rules: Any) -> tuple[list[Daypart], dict[str, dict[str, Any]]]:
    raw = rules.labor_standards or {}
    dayparts = [
        Daypart(d["name"], time.fromisoformat(d["start"]), time.fromisoformat(d["end"]))
        for d in raw.get("dayparts", [])
    ]
    return dayparts, dict(raw.get("roles", {}))


def needs_for(location: Any, days: list[date], rules: Any) -> list[Need]:
    """Headcount per day, daypart and role from the stored hourly covers forecast."""
    tz = ZoneInfo(location.timezone)
    dayparts, roles = _standards(rules)
    by_day: dict[date, dict[int, Decimal]] = defaultdict(dict)
    for r in selectors.forecast_rows(
        location, subject="covers", days=days, model_version=FORECAST_VERSION
    ).filter(hour__isnull=False):
        by_day[r.day][int(r.hour)] = r.value  # type: ignore[arg-type]
    out: list[Need] = []
    for day in days:
        hours = by_day.get(day, {})
        for dp in dayparts:
            peak = max((hours.get(h, Decimal(0)) for h in dp.hours()), default=Decimal(0))
            if peak <= 0:
                continue  # closed, or no history for this daypart
            for role, std in sorted(roles.items()):
                per_hour = int(std["covers_per_hour"])
                head = max(int(std.get("min_staff", 0)), math.ceil(peak / per_hour))
                if head <= 0:
                    continue
                out.append(
                    Need(
                        day=day,
                        daypart=dp,
                        role=role,
                        headcount=head,
                        peak_covers=peak,
                        covers_per_hour=per_hour,
                        starts_at=datetime.combine(day, dp.start, tz),
                        ends_at=datetime.combine(day, dp.end, tz),
                    )
                )
    return out


def _overlap_minutes(a0: datetime, a1: datetime, b0: datetime, b1: datetime) -> int:
    return max(int((min(a1, b1) - max(a0, b0)).total_seconds() // 60), 0)


def _covers(shift: Any, need: Need) -> bool:
    """An existing shift counts for a daypart when it spans at least half of it."""
    return (
        shift.role == need.role
        and _overlap_minutes(shift.starts_at, shift.ends_at, need.starts_at, need.ends_at) * 2
        >= need.minutes
    )


@dataclass
class Slot:
    need: Need
    user_id: int | None = None
    user_name: str = ""
    why_open: str = ""


@dataclass
class Planner:
    """Greedy assignment that never breaks a hard constraint."""

    location: Any
    ctx: Any  # staff.SchedulingContext
    week_start: date
    busy: dict[int, list[tuple[datetime, datetime]]] = field(default_factory=dict)
    minutes: dict[int, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.tz = ZoneInfo(self.location.timezone)
        self.rest = timedelta(hours=float(self.ctx.rules.min_rest_hours))
        self.cap = int(Decimal(self.ctx.rules.weekly_overtime_hours) * 60)
        self.busy, self.minutes = defaultdict(list), defaultdict(int)
        for s in self.ctx.shifts:
            if s.user_id is None:
                continue
            self.busy[s.user_id].append((s.starts_at, s.ends_at))
            if s.week.week_start == self.week_start:
                self.minutes[s.user_id] += staff.paid_minutes(s)

    def blockers(self, member: Any, need: Need, certification: str) -> list[str]:
        uid, day = member.user.pk, need.day
        start, end = need.starts_at, need.ends_at
        reasons = []
        if any(t.starts_on <= day <= t.ends_on for t in self.ctx.time_off.get(uid, [])):
            reasons.append("time off")
        windows = self.ctx.availability.get(uid, [])
        if windows and not any(
            a.weekday == day.weekday() and a.start_time <= start.time() and end.time() <= a.end_time
            for a in windows
        ):
            reasons.append("not available")
        mine = self.busy.get(uid, [])
        if any(s < end and start < e for s, e in mine):
            reasons.append("already on shift")
        elif any(
            s.astimezone(self.tz).date() != day
            and (timedelta(0) <= start - e < self.rest or timedelta(0) <= s - end < self.rest)
            for s, e in mine
        ):
            reasons.append("needs rest")
        if self.minutes.get(uid, 0) + need.minutes > self.cap:
            reasons.append("would go into overtime")
        if certification and not any(
            c.name.strip().lower() == certification.lower()
            and (c.expires_on is None or c.expires_on >= day)
            for c in self.ctx.certifications.get(uid, [])
        ):
            reasons.append(f"no valid {certification}")
        return reasons

    def fill(self, need: Need, certification: str) -> Slot:
        people = [m for m in self.ctx.members if need.role in m.roles]
        if not people:
            return Slot(need, why_open=f"no one has the {need.role} role")
        checked = [(m, self.blockers(m, need, certification)) for m in people]
        free = [m for m, why in checked if not why]
        if not free:
            why = "; ".join(f"{m.user.full_name}: {', '.join(r)}" for m, r in checked[:4])
            return Slot(need, why_open=why)
        pick = min(
            free, key=lambda m: (self.minutes.get(m.user.pk, 0), m.user.full_name, m.user.pk)
        )
        self.busy[pick.user.pk].append((need.starts_at, need.ends_at))
        self.minutes[pick.user.pk] += need.minutes
        return Slot(need, user_id=pick.user.pk, user_name=pick.user.full_name)


def _label(need: Need) -> str:
    return f"{need.day:%a} {need.daypart.name} {need.role}"


def draft_week(location: Any, week_start: date) -> list[Slot]:
    """The proposed new shifts for a week (assigned or open), respecting hard constraints."""
    days = [week_start + timedelta(days=i) for i in range(7)]
    ctx = staff.scheduling_context(location, week_start, week_start + timedelta(days=7))
    _, roles = _standards(ctx.rules)
    in_week = [s for s in ctx.shifts if s.week.week_start == week_start]
    planner = Planner(location, ctx, week_start)
    slots: list[Slot] = []
    for need in needs_for(location, days, ctx.rules):
        have = sum(1 for s in in_week if _covers(s, need))
        cert = str(roles.get(need.role, {}).get("certification") or "")
        for _ in range(max(need.headcount - have, 0)):
            slots.append(planner.fill(need, cert))
    return slots


def generate_draft_schedule(location: Any, week_start: date) -> int:
    """Raise one ``vanguard.draft_schedule`` recommendation for an unpublished week."""
    week = staff.get_week(location, week_start)
    if week is not None and week.published_at is not None:
        return 0
    slots = draft_week(location, week_start)
    if not slots:
        return 0
    assigned = [s for s in slots if s.user_id]
    open_slots = [s for s in slots if not s.user_id]
    hours = sum(s.need.minutes for s in slots) / 60
    covers = sum(
        r.value
        for r in selectors.forecast_rows(
            location,
            subject="covers",
            days=[week_start + timedelta(days=i) for i in range(7)],
            model_version=FORECAST_VERSION,
        ).filter(hour__isnull=True)
    )
    _, roles = _standards(staff.labor_settings(location))
    standards = ", ".join(
        f"{role} {std['covers_per_hour']} covers/hour (min {std.get('min_staff', 0)})"
        for role, std in sorted(roles.items())
    )
    lines = [
        f"Forecast for the week of {week_start:%b %d}: {covers:.0f} covers. "
        f"Labor standards: {standards}.",
        f"Proposed {len(slots)} new shifts ({hours:.0f} hours): {len(assigned)} assigned to "
        f"{len({s.user_id for s in assigned})} people, {len(open_slots)} left open.",
        "Every assigned shift respects availability, approved time off, minimum rest, the "
        "weekly overtime threshold and required certifications.",
    ]
    for s in open_slots[:6]:
        lines.append(f"Open: {_label(s.need)} ({s.why_open}).")
    if len(open_slots) > 6:
        lines.append(f"…and {len(open_slots) - 6} more open shifts.")
    payload = {
        "week_start": week_start.isoformat(),
        "shifts": [
            {
                "user_id": s.user_id,
                "user_name": s.user_name,
                "role": s.need.role,
                "starts_at": s.need.starts_at.isoformat(),
                "ends_at": s.need.ends_at.isoformat(),
                "daypart": s.need.daypart.name,
                "why_open": s.why_open,
            }
            for s in slots
        ],
    }
    return int(
        bool(
            services.recommend(
                location=location,
                domain="vanguard",
                kind="vanguard.draft_schedule",
                severity="info",
                title=f"Draft schedule for the week of {week_start:%b %d}: {len(slots)} shifts"
                + (f", {len(open_slots)} open" if open_slots else ""),
                explanation="\n".join(lines),
                evidence={
                    "week_start": week_start.isoformat(),
                    "forecast_covers": str(covers),
                    "forecast_model": FORECAST_VERSION,
                    "needs": [
                        {
                            "day": s.need.day.isoformat(),
                            "daypart": s.need.daypart.name,
                            "role": s.need.role,
                            "headcount": s.need.headcount,
                            "peak_covers": str(s.need.peak_covers),
                        }
                        for s in slots
                    ],
                },
                payload=payload,
                view_permission=perms.STAFF_SCHEDULE,
                model_version=MODEL_VERSION,
                dedupe_key=f"vanguard:draft:{week_start.isoformat()}",
                source="model",
            )
        )
    )


def staffing_warnings(location: Any, as_of: date) -> int:
    """Warn when a published week has a daypart ≥ 20 % short of forecast person-hours."""
    rules = staff.labor_settings(location)
    monday = as_of - timedelta(days=as_of.weekday())
    made = 0
    for week_start in (monday, monday + timedelta(days=7)):
        week = staff.get_week(location, week_start)
        if week is None or week.published_at is None:
            continue
        days = [d for d in (week_start + timedelta(days=i) for i in range(7)) if d >= as_of]
        published = [s for s in staff.week_shifts(location, week_start) if s.status == "published"]
        groups: dict[tuple[date, str], list[Need]] = defaultdict(list)
        for need in needs_for(location, days, rules):
            groups[(need.day, need.daypart.name)].append(need)
        for (day, part), group in groups.items():
            first = group[0]
            needed = sum(n.headcount * n.minutes for n in group)
            by_role = []
            scheduled = 0
            for n in group:
                mins = sum(
                    _overlap_minutes(s.starts_at, s.ends_at, n.starts_at, n.ends_at)
                    for s in published
                    if s.role == n.role
                )
                scheduled += mins
                by_role.append(
                    f"{n.role} {Decimal(mins) / n.minutes:.1f} scheduled vs {n.headcount} needed"
                )
            short_bp = (needed - scheduled) * 10_000 // needed if needed else 0
            if short_bp < UNDERSTAFFED_BP:
                continue
            pct = short_bp // 100
            made += bool(
                services.recommend(
                    location=location,
                    domain="vanguard",
                    kind="vanguard.understaffed",
                    severity="warning",
                    title=f"{day:%A} {part} looks {pct}% understaffed vs forecast",
                    explanation=(
                        f"Forecast peaks at {first.peak_covers:.0f} covers an hour on "
                        f"{day:%a %b %d} {first.daypart.start:%H:%M}–{first.daypart.end:%H:%M}. "
                        f"Average staff on shift: {'; '.join(by_role)}. That is "
                        f"{scheduled / 60:.1f} of {needed / 60:.1f} person-hours needed. "
                        "Add or extend shifts in the schedule, or adjust the labor standards."
                    ),
                    evidence={
                        "day": day.isoformat(),
                        "daypart": part,
                        "needed_minutes": needed,
                        "scheduled_minutes": scheduled,
                        "short_bp": short_bp,
                        "peak_covers": str(first.peak_covers),
                        "rule": f">= {UNDERSTAFFED_BP // 100}% below forecast person-hours",
                    },
                    view_permission=perms.STAFF_SCHEDULE,
                    model_version=MODEL_VERSION,
                    dedupe_key=f"vanguard:understaffed:{day.isoformat()}:{part}",
                    expires_at=first.ends_at,
                    source="model",
                )
            )
    return made


def _parse_when(value: Any) -> datetime:
    when = datetime.fromisoformat(str(value))
    if when.tzinfo is None:
        raise ValueError("naive datetime")
    return when


@register("vanguard.draft_schedule", permission=perms.STAFF_SCHEDULE)
def create_draft_shifts(rec: Any, actor: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """Approving a draft schedule creates DRAFT shifts as the approver. Never publishes."""
    location = rec.location
    tz = ZoneInfo(location.timezone)
    try:
        week_start = date.fromisoformat(str(payload["week_start"]))
        rows: list[dict[str, Any]] = [
            {
                "user_id": None if r.get("user_id") in (None, "") else int(r["user_id"]),
                "role": str(r["role"]),
                "starts_at": _parse_when(r["starts_at"]),
                "ends_at": _parse_when(r["ends_at"]),
            }
            for r in payload["shifts"]
        ]
    except (KeyError, TypeError, ValueError):
        raise errors.ValidationError(
            fields={"shifts": ["Each shift needs a role, start and end."]}
        ) from None
    if not rows:
        raise errors.ValidationError(fields={"shifts": ["Keep at least one shift."]})
    for r in rows:
        local = r["starts_at"].astimezone(tz).date()
        if local - timedelta(days=local.weekday()) != week_start:
            raise errors.ValidationError(fields={"shifts": ["Every shift must be in that week."]})
    week = staff.get_week(location, week_start)
    if week is not None and week.published_at is not None:
        raise errors.BusinessRuleViolation(
            "That week is already published. Add shifts in the schedule builder instead.",
            code="week_published",
        )
    created = [
        staff_services.save_shift(location=location, data={**r, "notes": DRAFT_NOTE}, actor=actor)
        for r in rows
    ]
    if any(s.status != "draft" for s in created):  # published concurrently: roll everything back
        raise errors.BusinessRuleViolation(
            "That week was published meanwhile. Nothing was added.", code="week_published"
        )
    conflicts = staff.analyze_week(location, week_start).conflicts
    ids = {s.id for s in created}
    return {
        "week_start": week_start.isoformat(),
        "shifts_created": len(created),
        "shift_ids": [str(s.id) for s in created],
        "conflicts": sum(1 for sid in conflicts if sid in ids),
    }
