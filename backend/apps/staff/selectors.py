from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db.models import QuerySet

from apps.accounts import selectors as accounts
from apps.core.lookups import get_or_404
from apps.core.money import multiply

from .models import (
    Availability,
    Break,
    Certification,
    EmployeeDocument,
    LaborSettings,
    RequestStatus,
    ScheduleWeek,
    Shift,
    ShiftSwap,
    ShiftTemplate,
    StaffProfile,
    TimeEntry,
    TimeOffRequest,
    WageRate,
)

# --- Lookups -------------------------------------------------------------------------------------


def labor_settings(location: Any) -> LaborSettings:
    found = LaborSettings.objects.filter(location=location).first()
    return found or LaborSettings(organization_id=location.organization_id, location=location)


def profile(org: Any, user_id: int) -> StaffProfile | None:
    return StaffProfile.objects.filter(organization=org, user_id=user_id).first()


def wage_rates(location: Any, user_id: int | None = None) -> QuerySet[WageRate]:
    qs = WageRate.objects.filter(location=location)
    if user_id is not None:
        qs = qs.filter(user_id=user_id)
    return qs.order_by("user_id", "role", "-effective_from")


def wage_for(location: Any, user_id: int, role: str, on: date) -> int:
    rate = (
        WageRate.objects.filter(
            location=location, user_id=user_id, role=role, effective_from__lte=on
        )
        .order_by("-effective_from")
        .values_list("hourly_rate", flat=True)
        .first()
    )
    return int(rate or 0)


def certifications(org: Any, user_id: int | None = None) -> QuerySet[Certification]:
    qs = Certification.objects.filter(organization=org)
    if user_id is not None:
        qs = qs.filter(user_id=user_id)
    return qs.order_by("expires_on")


def get_certification(org: Any, cert_id: UUID | str) -> Certification:
    return get_or_404(certifications(org), cert_id)


def documents(org: Any, user_id: int) -> QuerySet[EmployeeDocument]:
    return EmployeeDocument.objects.filter(organization=org, user_id=user_id).order_by("name")


def get_document(org: Any, document_id: UUID | str) -> EmployeeDocument:
    return get_or_404(EmployeeDocument.objects.filter(organization=org), document_id)


def availability(location: Any, user_id: int) -> QuerySet[Availability]:
    return Availability.objects.filter(location=location, user_id=user_id).order_by(
        "weekday", "start_time"
    )


def time_off(location: Any, *, user_id: int | None = None) -> QuerySet[TimeOffRequest]:
    qs = TimeOffRequest.objects.filter(location=location)
    if user_id is not None:
        qs = qs.filter(user_id=user_id)
    return qs.order_by("-starts_on")


def get_time_off(location: Any, request_id: UUID | str) -> TimeOffRequest:
    return get_or_404(time_off(location), request_id)


def get_week(location: Any, week_start: date) -> ScheduleWeek | None:
    return ScheduleWeek.objects.filter(location=location, week_start=week_start).first()


def shifts(location: Any) -> QuerySet[Shift]:
    return Shift.objects.filter(organization_id=location.organization_id, location=location)


def get_shift(location: Any, shift_id: UUID | str) -> Shift:
    return get_or_404(shifts(location).select_related("week"), shift_id)


def week_shifts(location: Any, week_start: date) -> list[Shift]:
    return list(
        shifts(location)
        .filter(week__week_start=week_start)
        .select_related("user")
        .order_by("starts_at", "role")
    )


def templates(location: Any) -> QuerySet[ShiftTemplate]:
    return ShiftTemplate.objects.filter(location=location).order_by("weekday", "start_time")


def get_template(location: Any, template_id: UUID | str) -> ShiftTemplate:
    return get_or_404(templates(location), template_id)


def swaps(location: Any) -> QuerySet[ShiftSwap]:
    return (
        ShiftSwap.objects.filter(location=location)
        .select_related("shift", "offered_by", "claimed_by")
        .order_by("-created_at")
    )


def get_swap(location: Any, swap_id: UUID | str) -> ShiftSwap:
    return get_or_404(swaps(location), swap_id)


def entries(location: Any) -> QuerySet[TimeEntry]:
    return TimeEntry.objects.filter(
        organization_id=location.organization_id, location=location
    ).prefetch_related("breaks")


def get_entry(location: Any, entry_id: UUID | str) -> TimeEntry:
    return get_or_404(entries(location), entry_id)


def open_entry(location: Any, user_id: int) -> TimeEntry | None:
    return entries(location).filter(user_id=user_id, clock_out__isnull=True).first()


def open_break(entry: TimeEntry) -> Break | None:
    return Break.objects.filter(entry=entry, ended_at__isnull=True).first()


def shift_to_clock(location: Any, user_id: int, at: datetime) -> Shift | None:
    """The user's published shift starting within 12 hours either side of ``at``."""
    return (
        shifts(location)
        .filter(
            user_id=user_id,
            status="published",
            starts_at__gte=at - timedelta(hours=12),
            starts_at__lte=at + timedelta(hours=12),
        )
        .order_by("starts_at")
        .first()
    )


def staff_at(location: Any) -> list[Any]:
    """Users with a role at the location, with their roles."""
    return accounts.staff_at_location(location)


# --- Scheduling analysis (STF-03) ----------------------------------------------------------------


def paid_minutes(shift: Shift) -> int:
    return max(
        int((shift.ends_at - shift.starts_at).total_seconds() // 60) - shift.break_minutes, 0
    )


@dataclass
class WeekAnalysis:
    conflicts: dict[UUID, list[str]] = field(default_factory=dict)
    labor_cost: int = 0
    scheduled_minutes: int = 0
    labor_percent_bp: int | None = None


def analyze_week(location: Any, week_start: date) -> WeekAnalysis:
    """Conflicts per shift and projected labor cost (STF-03)."""
    rules = labor_settings(location)
    tz = ZoneInfo(location.timezone)
    week = get_week(location, week_start)
    rows = week_shifts(location, week_start)
    result = WeekAnalysis()
    user_ids = {s.user_id for s in rows if s.user_id}
    avail: dict[int, list[Availability]] = defaultdict(list)
    for a in Availability.objects.filter(location=location, user_id__in=user_ids):
        avail[a.user_id].append(a)
    offs: dict[int, list[TimeOffRequest]] = defaultdict(list)
    for t in TimeOffRequest.objects.filter(
        location=location,
        user_id__in=user_ids,
        status=RequestStatus.APPROVED,
        ends_on__gte=week_start - timedelta(days=1),
        starts_on__lte=week_start + timedelta(days=7),
    ):
        offs[t.user_id].append(t)
    expired: dict[int, list[Certification]] = defaultdict(list)
    for c in Certification.objects.filter(
        organization_id=location.organization_id,
        user_id__in=user_ids,
        expires_on__isnull=False,
        expires_on__lt=week_start + timedelta(days=7),
    ):
        expired[c.user_id].append(c)
    # Neighbouring shifts outside the week matter for rest time.
    around = list(
        shifts(location).filter(
            user_id__in=user_ids,
            starts_at__gte=datetime.combine(
                week_start - timedelta(days=2), datetime.min.time(), tz
            ),
            starts_at__lt=datetime.combine(week_start + timedelta(days=9), datetime.min.time(), tz),
        )
    )
    by_user: dict[int, list[Shift]] = defaultdict(list)
    for s in around:
        if s.user_id is not None:
            by_user[s.user_id].append(s)
    weekly_minutes: dict[int, int] = defaultdict(int)
    for s in rows:
        if s.user_id:
            weekly_minutes[s.user_id] += paid_minutes(s)
    rest = timedelta(hours=float(rules.min_rest_hours))
    for s in rows:
        issues: list[str] = []
        minutes = paid_minutes(s)
        result.scheduled_minutes += minutes
        if s.user_id:
            local_start, local_end = s.starts_at.astimezone(tz), s.ends_at.astimezone(tz)
            windows = [a for a in avail[s.user_id] if a.weekday == local_start.weekday()]
            if avail[s.user_id] and not any(
                a.start_time <= local_start.time()
                and (local_end.date() > local_start.date() or local_end.time() <= a.end_time)
                for a in windows
            ):
                issues.append("unavailable")
            if any(t.starts_on <= local_start.date() <= t.ends_on for t in offs[s.user_id]):
                issues.append("time_off")
            mine = [o for o in by_user[s.user_id] if o.id != s.id]
            if any(o.starts_at < s.ends_at and s.starts_at < o.ends_at for o in mine):
                issues.append("overlap")
            elif any(
                # Split shifts on the same day are fine; the rule is about overnight rest.
                o.starts_at.astimezone(tz).date() != local_start.date()
                and (
                    timedelta(0) <= s.starts_at - o.ends_at < rest
                    or timedelta(0) <= o.starts_at - s.ends_at < rest
                )
                for o in mine
            ):
                issues.append("rest")
            if weekly_minutes[s.user_id] > float(rules.weekly_overtime_hours) * 60:
                issues.append("overtime")
            if any(c.expires_on and c.expires_on < local_start.date() for c in expired[s.user_id]):
                issues.append("certification")
            rate = wage_for(location, s.user_id, s.role, local_start.date())
            result.labor_cost += multiply(rate, Decimal(minutes) / 60)
        if issues:
            result.conflicts[s.id] = issues
    if week is not None and week.forecast_sales:
        result.labor_percent_bp = int(result.labor_cost * 10_000 // int(week.forecast_sales))
    return result


# --- Timesheets (STF-06) -------------------------------------------------------------------------


def worked_minutes(entry: TimeEntry, *, now: datetime | None = None) -> int:
    end = entry.clock_out or now
    if end is None:
        return 0
    total = (end - entry.clock_in).total_seconds() / 60
    for b in entry.breaks.all():
        if not b.paid:
            total -= ((b.ended_at or end) - b.started_at).total_seconds() / 60
    return max(int(total), 0)


@dataclass
class TimesheetRow:
    user_id: int
    name: str
    regular_minutes: int = 0
    overtime_minutes: int = 0
    regular_pay: int = 0
    overtime_pay: int = 0
    days: dict[str, int] = field(default_factory=dict)
    entries: int = 0

    @property
    def total_pay(self) -> int:
        return self.regular_pay + self.overtime_pay


def timesheet(location: Any, week_start: date) -> list[TimesheetRow]:
    """Weekly hours with the location's overtime rules applied in clock order."""
    rules = labor_settings(location)
    weekly_cap = int(float(rules.weekly_overtime_hours) * 60)
    daily_cap = int(float(rules.daily_overtime_hours) * 60) if rules.daily_overtime_hours else None
    multiplier = Decimal(rules.overtime_multiplier_bp) / 10_000
    rows: dict[int, TimesheetRow] = {}
    qs = (
        entries(location)
        .filter(
            business_day__gte=week_start,
            business_day__lt=week_start + timedelta(days=7),
            clock_out__isnull=False,
        )
        .select_related("user")
        .order_by("clock_in")
    )
    day_minutes: dict[tuple[int, date], int] = defaultdict(int)
    for e in qs:
        row = rows.setdefault(e.user_id, TimesheetRow(user_id=e.user_id, name=e.user.full_name))
        minutes = worked_minutes(e)
        row.entries += 1
        key = e.business_day.isoformat()
        row.days[key] = row.days.get(key, 0) + minutes
        # Overtime: minutes past the daily cap, then minutes past the weekly cap.
        before_day = day_minutes[(e.user_id, e.business_day)]
        day_minutes[(e.user_id, e.business_day)] += minutes
        daily_ot = 0
        if daily_cap is not None:
            daily_ot = max(0, before_day + minutes - max(daily_cap, before_day))
        regular_part = minutes - daily_ot
        room = max(weekly_cap - row.regular_minutes, 0)
        weekly_ot = max(regular_part - room, 0)
        regular = regular_part - weekly_ot
        overtime = daily_ot + weekly_ot
        rate = wage_for(location, e.user_id, e.role, e.business_day)
        row.regular_minutes += regular
        row.overtime_minutes += overtime
        row.regular_pay += multiply(rate, Decimal(regular) / 60)
        row.overtime_pay += multiply(rate, Decimal(overtime) / 60 * multiplier)
    return sorted(rows.values(), key=lambda r: r.name)


def hours_by_user(location: Any, start: date, end: date) -> dict[int, int]:
    """Worked minutes per user for business days in [start, end) (tip pooling, labor %)."""
    out: dict[int, int] = defaultdict(int)
    for e in entries(location).filter(
        business_day__gte=start, business_day__lt=end, clock_out__isnull=False
    ):
        out[e.user_id] += worked_minutes(e)
    return dict(out)


def labor_cost(location: Any, start: date, end: date, *, now: datetime | None = None) -> int:
    """Wages for worked time (open entries count up to ``now``), without overtime premiums."""
    total = 0
    for e in entries(location).filter(business_day__gte=start, business_day__lt=end):
        rate = wage_for(location, e.user_id, e.role, e.business_day)
        total += multiply(rate, Decimal(worked_minutes(e, now=now)) / 60)
    return total


def roles_by_user(location: Any, user_ids: list[int], start: date, end: date) -> dict[int, str]:
    """The role each user mostly clocked in as over a period."""
    counts: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for e in entries(location).filter(
        user_id__in=user_ids, business_day__gte=start, business_day__lt=end
    ):
        counts[e.user_id][e.role] += worked_minutes(e) or 1
    return {u: max(r.items(), key=lambda kv: kv[1])[0] for u, r in counts.items()}


# --- Assisted scheduling inputs (STF-07) ---------------------------------------------------------


@dataclass
class SchedulingContext:
    """Everything a schedule generator needs to respect hard constraints for a date range."""

    rules: LaborSettings
    members: list[Any]  # accounts StaffMember (user, roles)
    availability: dict[int, list[Availability]]
    time_off: dict[int, list[TimeOffRequest]]  # approved only
    certifications: dict[int, list[Certification]]
    shifts: list[Shift]  # existing shifts from two days before to two days after the range


def scheduling_context(location: Any, start: date, end: date) -> SchedulingContext:
    """Inputs for days in [start, end): staff, availability, approved time off,
    certifications and the shifts already around that range."""
    tz = ZoneInfo(location.timezone)
    members = staff_at(location)
    user_ids = [m.user.pk for m in members]
    avail: dict[int, list[Availability]] = defaultdict(list)
    for a in Availability.objects.filter(location=location, user_id__in=user_ids):
        avail[a.user_id].append(a)
    offs: dict[int, list[TimeOffRequest]] = defaultdict(list)
    for t in TimeOffRequest.objects.filter(
        location=location,
        user_id__in=user_ids,
        status=RequestStatus.APPROVED,
        ends_on__gte=start,
        starts_on__lt=end,
    ):
        offs[t.user_id].append(t)
    certs: dict[int, list[Certification]] = defaultdict(list)
    for c in Certification.objects.filter(
        organization_id=location.organization_id, user_id__in=user_ids
    ):
        certs[c.user_id].append(c)
    around = list(
        shifts(location)
        .filter(
            starts_at__gte=datetime.combine(start - timedelta(days=2), datetime.min.time(), tz),
            starts_at__lt=datetime.combine(end + timedelta(days=2), datetime.min.time(), tz),
        )
        .select_related("week")
        .order_by("starts_at")
    )
    return SchedulingContext(
        rules=labor_settings(location),
        members=members,
        availability=dict(avail),
        time_off=dict(offs),
        certifications=dict(certs),
        shifts=around,
    )
