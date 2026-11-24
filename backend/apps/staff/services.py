"""Employees, availability, scheduling, swaps and the time clock (STF-01..05)."""

from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts import permissions as perms
from apps.accounts import selectors as accounts_selectors
from apps.accounts import services as accounts
from apps.audit import services as audit
from apps.core import errors
from apps.core.crypto import decrypt_bytes, encrypt_bytes
from apps.core.events import publish
from apps.core.ids import uuid7
from apps.core.time import business_day
from apps.notifications import services as notifications

from . import selectors
from .events import ShiftPublished, TimeEntryClosed
from .models import (
    Availability,
    Break,
    Certification,
    EmployeeDocument,
    LaborSettings,
    RequestStatus,
    ScheduleWeek,
    Shift,
    ShiftStatus,
    ShiftSwap,
    ShiftTemplate,
    StaffProfile,
    SwapStatus,
    TimeEntry,
    TimeOffRequest,
    WageRate,
)

MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
MAX_SHIFT = timedelta(hours=16)


def _actor_id(actor: Any) -> int | None:
    return getattr(actor, "pk", None)


def _member(location: Any, user_id: int) -> Any:
    return accounts_selectors.get_staff_member(location, user_id)


def _audit(location: Any, actor: Any, action: str, obj: str, oid: Any, **kw: Any) -> None:
    audit.record(
        organization_id=location.organization_id,
        location_id=location.id,
        actor_id=_actor_id(actor),
        action=action,
        object_type=obj,
        object_id=str(oid),
        **kw,
    )


def _tell(location: Any, user_id: int | None, title: str, body: str = "", link: str = "") -> None:
    if user_id:
        notifications.notify(
            organization_id=location.organization_id,
            location_id=location.id,
            user_id=user_id,
            kind="staff",
            title=title,
            body=body,
            link=link,
        )


# --- Employees (STF-01) --------------------------------------------------------------------------


@transaction.atomic
def save_profile(*, location: Any, user_id: int, data: dict[str, Any]) -> StaffProfile:
    _member(location, user_id)
    found, _ = StaffProfile.objects.get_or_create(
        organization_id=location.organization_id, user_id=user_id
    )
    for key in ("phone", "emergency_contact_name", "emergency_contact_phone", "hire_date", "notes"):
        if key in data:
            setattr(found, key, data[key])
    found.save()
    return found


@transaction.atomic
def set_wage_rate(
    *,
    location: Any,
    user_id: int,
    role: str,
    hourly_rate: int,
    effective_from: date,
    actor: Any,
) -> WageRate:
    user = _member(location, user_id)
    if role not in accounts_selectors.roles_at_location(user, location):
        raise errors.ValidationError(fields={"role": ["This person does not have that role here."]})
    if not isinstance(hourly_rate, int) or hourly_rate < 0:
        raise errors.ValidationError(fields={"hourly_rate": ["Enter cents per hour."]})
    before = selectors.wage_for(location, user_id, role, effective_from)
    rate, _ = WageRate.objects.update_or_create(
        location=location,
        user_id=user_id,
        role=role,
        effective_from=effective_from,
        defaults={"organization_id": location.organization_id, "hourly_rate": hourly_rate},
    )
    _audit(
        location,
        actor,
        "staff.wage_changed",
        "user",
        user_id,
        before={"role": role, "hourly_rate": before},
        after={"role": role, "hourly_rate": hourly_rate, "from": effective_from.isoformat()},
    )
    return rate


@transaction.atomic
def save_certification(
    *, location: Any, user_id: int, data: dict[str, Any], cert: Certification | None = None
) -> Certification:
    _member(location, user_id)
    target = cert or Certification(organization_id=location.organization_id, user_id=user_id)
    for key in ("name", "expires_on"):
        if key in data:
            setattr(target, key, data[key])
    target.save()
    return target


@transaction.atomic
def delete_certification(*, cert: Certification) -> None:
    cert.delete()


@transaction.atomic
def upload_document(
    *, location: Any, user_id: int, name: str, content_type: str, data: bytes, actor: Any
) -> EmployeeDocument:
    """Encrypt and store an employee document (STF-01). Access is logged."""
    _member(location, user_id)
    if not data or len(data) > MAX_DOCUMENT_BYTES:
        raise errors.ValidationError(fields={"file": ["Upload a file up to 10 MB."]})
    key = f"documents/{location.organization_id}/{uuid7()}"
    stored = default_storage.save(key, ContentFile(encrypt_bytes(data)))
    document = EmployeeDocument.objects.create(
        organization_id=location.organization_id,
        user_id=user_id,
        name=name[:120],
        content_type=content_type[:100] or "application/octet-stream",
        size=len(data),
        storage_key=stored,
        created_by=actor,
    )
    _audit(
        location,
        actor,
        "staff.document_uploaded",
        "employee_document",
        document.id,
        after={"user": user_id, "name": document.name},
    )
    return document


def read_document(*, location: Any, document: EmployeeDocument, actor: Any) -> bytes:
    with default_storage.open(document.storage_key, "rb") as fh:
        data = decrypt_bytes(fh.read())
    _audit(
        location,
        actor,
        "staff.document_viewed",
        "employee_document",
        document.id,
        after={"user": document.user_id},
    )
    return data


@transaction.atomic
def delete_document(*, location: Any, document: EmployeeDocument, actor: Any) -> None:
    key = document.storage_key
    _audit(
        location,
        actor,
        "staff.document_deleted",
        "employee_document",
        document.id,
        before={"user": document.user_id, "name": document.name},
    )
    document.delete()
    transaction.on_commit(lambda: default_storage.delete(key))


def _hhmm(value: Any) -> str:
    try:
        parsed = time.fromisoformat(str(value))
    except ValueError:
        raise errors.ValidationError(
            fields={"labor_standards": ["Daypart times are HH:MM."]}
        ) from None
    return parsed.strftime("%H:%M")


def clean_labor_standards(value: Any) -> dict[str, Any]:
    """Validate and normalise the STF-07 labor standards (see ``default_labor_standards``)."""
    bad = errors.ValidationError(
        fields={"labor_standards": ["Give dayparts and per-role standards."]}
    )
    if not isinstance(value, dict):
        raise bad
    dayparts = []
    for d in value.get("dayparts") or []:
        if not isinstance(d, dict) or not str(d.get("name", "")).strip():
            raise bad
        start, end = _hhmm(d.get("start")), _hhmm(d.get("end"))
        if end <= start:
            raise errors.ValidationError(
                fields={"labor_standards": ["A daypart must end after it starts (same day)."]}
            )
        dayparts.append({"name": str(d["name"]).strip()[:20], "start": start, "end": end})
    roles: dict[str, Any] = {}
    raw_roles = value.get("roles") or {}
    if not isinstance(raw_roles, dict):
        raise bad
    for role, std in raw_roles.items():
        if role not in perms.Role.values or not isinstance(std, dict):
            raise errors.ValidationError(fields={"labor_standards": [f"Unknown role {role}."]})
        try:
            per_hour, minimum = int(std.get("covers_per_hour", 0)), int(std.get("min_staff", 0))
        except (TypeError, ValueError):
            raise bad from None
        if per_hour <= 0 or minimum < 0:
            raise errors.ValidationError(
                fields={"labor_standards": ["Covers per hour must be above 0; minimum staff ≥ 0."]}
            )
        roles[role] = {
            "covers_per_hour": per_hour,
            "min_staff": minimum,
            "certification": str(std.get("certification") or "").strip()[:80],
        }
    return {"dayparts": dayparts, "roles": roles}


@transaction.atomic
def update_labor_settings(*, location: Any, data: dict[str, Any], actor: Any) -> LaborSettings:
    current, _ = LaborSettings.objects.get_or_create(
        location=location, defaults={"organization_id": location.organization_id}
    )
    fields = [
        f.name
        for f in LaborSettings._meta.fields
        if f.name
        not in ("id", "organization", "location", "created_by", "created_at", "updated_at")
    ]
    before = {k: str(getattr(current, k)) for k in fields}
    for key in fields:
        if key in data:
            setattr(current, key, data[key])
    if current.tip_pool_method not in ("none", "hours", "points"):
        raise errors.ValidationError(fields={"tip_pool_method": ["Use none, hours or points."]})
    current.labor_standards = clean_labor_standards(current.labor_standards)
    current.save()
    _audit(
        location,
        actor,
        "staff.labor_settings_changed",
        "labor_settings",
        current.id,
        before=before,
        after={k: str(getattr(current, k)) for k in fields},
    )
    return current


# --- Availability and time off (STF-02) ----------------------------------------------------------


@transaction.atomic
def set_availability(
    *, location: Any, user_id: int, rows: list[dict[str, Any]]
) -> list[Availability]:
    _member(location, user_id)
    for r in rows:
        if not 0 <= int(r["weekday"]) <= 6 or r["end_time"] <= r["start_time"]:
            raise errors.ValidationError(
                fields={"rows": ["Each window needs a weekday 0–6 and an end after its start."]}
            )
    Availability.objects.filter(location=location, user_id=user_id).delete()
    return list(
        Availability.objects.bulk_create(
            Availability(
                organization_id=location.organization_id,
                location=location,
                user_id=user_id,
                weekday=int(r["weekday"]),
                start_time=r["start_time"],
                end_time=r["end_time"],
            )
            for r in rows
        )
    )


@transaction.atomic
def request_time_off(
    *, location: Any, user: Any, starts_on: date, ends_on: date, reason: str = ""
) -> TimeOffRequest:
    _member(location, user.pk)
    if ends_on < starts_on:
        raise errors.ValidationError(fields={"ends_on": ["Ends before it starts."]})
    request = TimeOffRequest.objects.create(
        organization_id=location.organization_id,
        location=location,
        user=user,
        starts_on=starts_on,
        ends_on=ends_on,
        reason=reason[:200],
        created_by=user,
    )
    for manager_id in accounts_selectors.users_with_permission(location, perms.STAFF_SCHEDULE):
        _tell(
            location,
            manager_id,
            f"{user.full_name} asked for time off",
            f"{starts_on.isoformat()} to {ends_on.isoformat()}",
        )
    return request


@transaction.atomic
def decide_time_off(*, request: TimeOffRequest, approve: bool, actor: Any) -> TimeOffRequest:
    request = TimeOffRequest.objects.select_for_update().get(pk=request.pk)
    if request.status != RequestStatus.PENDING:
        raise errors.InvalidTransition("This request was already decided.", code="already_decided")
    request.status = RequestStatus.APPROVED if approve else RequestStatus.DENIED
    request.decided_by = actor
    request.decided_at = timezone.now()
    request.save()
    word = "approved" if approve else "declined"
    _tell(
        request.location,
        request.user_id,
        f"Your time off was {word}",
        f"{request.starts_on.isoformat()} to {request.ends_on.isoformat()}",
    )
    return request


@transaction.atomic
def cancel_time_off(*, request: TimeOffRequest, user: Any) -> TimeOffRequest:
    request = TimeOffRequest.objects.select_for_update().get(pk=request.pk)
    if request.user_id != user.pk:
        raise errors.NotFound()
    if request.status in (RequestStatus.DENIED, RequestStatus.CANCELED):
        return request
    request.status = RequestStatus.CANCELED
    request.save()
    return request


# --- Schedule (STF-03) ---------------------------------------------------------------------------


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def week_for(location: Any, week_start: date) -> ScheduleWeek:
    if week_start.weekday() != 0:
        raise errors.ValidationError(fields={"week_start": ["Weeks start on Monday."]})
    week, _ = ScheduleWeek.objects.get_or_create(
        location=location,
        week_start=week_start,
        defaults={"organization_id": location.organization_id},
    )
    return week


@transaction.atomic
def set_forecast(*, location: Any, week_start: date, forecast_sales: int) -> ScheduleWeek:
    week = week_for(location, week_start)
    week.forecast_sales = forecast_sales
    week.save(update_fields=["forecast_sales", "updated_at"])
    return week


@transaction.atomic
def save_shift(
    *, location: Any, data: dict[str, Any], actor: Any, shift: Shift | None = None
) -> Shift:
    starts_at = data.get("starts_at", shift.starts_at if shift else None)
    ends_at = data.get("ends_at", shift.ends_at if shift else None)
    if starts_at is None or ends_at is None or ends_at <= starts_at:
        raise errors.ValidationError(fields={"ends_at": ["A shift must end after it starts."]})
    if ends_at - starts_at > MAX_SHIFT:
        raise errors.ValidationError(fields={"ends_at": ["Shifts are at most 16 hours."]})
    user_id = data.get("user_id", shift.user_id if shift else None)
    role = data.get("role", shift.role if shift else "")
    if user_id is not None:
        member = _member(location, user_id)
        if role not in accounts_selectors.roles_at_location(member, location):
            raise errors.ValidationError(fields={"role": ["This person does not have that role."]})
    local = starts_at.astimezone(ZoneInfo(location.timezone))
    week = week_for(location, monday_of(local.date()))
    previous_user = shift.user_id if shift else None
    target = shift or Shift(
        organization_id=location.organization_id, location=location, created_by=actor
    )
    target.week = week
    target.user_id = user_id
    target.role = role
    target.starts_at, target.ends_at = starts_at, ends_at
    for key in ("break_minutes", "notes"):
        if key in data:
            setattr(target, key, data[key])
    if week.published_at is not None:
        target.status = ShiftStatus.PUBLISHED
    target.save()
    if target.status == ShiftStatus.PUBLISHED:
        when = local.strftime("%a %d %b %H:%M")
        _tell(location, user_id, "Your schedule changed", f"Shift {when}")
        if previous_user and previous_user != user_id:
            _tell(location, previous_user, "A shift was removed from your schedule", when)
    return target


@transaction.atomic
def delete_shift(*, shift: Shift, actor: Any) -> None:
    if shift.status == ShiftStatus.PUBLISHED:
        when = shift.starts_at.astimezone(ZoneInfo(shift.location.timezone)).strftime(
            "%a %d %b %H:%M"
        )
        _tell(shift.location, shift.user_id, "A shift was removed from your schedule", when)
    shift.delete()


@transaction.atomic
def copy_week(*, location: Any, from_week: date, to_week: date, actor: Any) -> list[Shift]:
    """Copy last week's shifts into a later week as drafts (STF-03)."""
    if to_week <= from_week:
        raise errors.ValidationError(fields={"to_week": ["Copy into a later week."]})
    target = week_for(location, to_week)
    delta = to_week - from_week
    tz = ZoneInfo(location.timezone)
    made = []
    for s in selectors.week_shifts(location, week_for(location, from_week).week_start):
        # Keep wall-clock times across DST changes.
        start = (s.starts_at.astimezone(tz).replace(tzinfo=None) + delta).replace(tzinfo=tz)
        end = (s.ends_at.astimezone(tz).replace(tzinfo=None) + delta).replace(tzinfo=tz)
        made.append(
            Shift(
                organization_id=location.organization_id,
                location=location,
                week=target,
                user_id=s.user_id,
                role=s.role,
                starts_at=start,
                ends_at=end,
                break_minutes=s.break_minutes,
                notes=s.notes,
                status=ShiftStatus.PUBLISHED if target.published_at else ShiftStatus.DRAFT,
                created_by=actor,
            )
        )
    return list(Shift.objects.bulk_create(made))


@transaction.atomic
def save_template(
    *, location: Any, data: dict[str, Any], template: ShiftTemplate | None = None
) -> ShiftTemplate:
    target = template or ShiftTemplate(organization_id=location.organization_id, location=location)
    for key in ("name", "role", "weekday", "start_time", "end_time", "break_minutes"):
        if key in data:
            setattr(target, key, data[key])
    if not 0 <= target.weekday <= 6:
        raise errors.ValidationError(fields={"weekday": ["0 (Monday) to 6 (Sunday)."]})
    target.save()
    return target


@transaction.atomic
def apply_templates(*, location: Any, week_start: date, actor: Any) -> list[Shift]:
    """Create open shifts for the week from the location's templates."""
    week = week_for(location, week_start)
    tz = ZoneInfo(location.timezone)
    made = []
    for t in selectors.templates(location):
        day = week_start + timedelta(days=t.weekday)
        start = datetime.combine(day, t.start_time, tz)
        end_day = day + timedelta(days=1) if t.end_time <= t.start_time else day
        made.append(
            Shift(
                organization_id=location.organization_id,
                location=location,
                week=week,
                role=t.role,
                starts_at=start,
                ends_at=datetime.combine(end_day, t.end_time, tz),
                break_minutes=t.break_minutes,
                notes=t.name,
                status=ShiftStatus.PUBLISHED if week.published_at else ShiftStatus.DRAFT,
                created_by=actor,
            )
        )
    return list(Shift.objects.bulk_create(made))


@transaction.atomic
def publish_week(*, location: Any, week_start: date, actor: Any) -> ScheduleWeek:
    """Publish the week and tell everyone on it (J-08)."""
    week = ScheduleWeek.objects.select_for_update().get(pk=week_for(location, week_start).pk)
    drafts = Shift.objects.filter(week=week, status=ShiftStatus.DRAFT)
    user_ids = sorted({u for u in drafts.values_list("user_id", flat=True) if u})
    drafts.update(status=ShiftStatus.PUBLISHED, updated_at=timezone.now())
    week.published_at = timezone.now()
    week.published_by = actor
    week.save()
    label = week_start.strftime("%d %b")
    for uid in user_ids:
        _tell(
            location,
            uid,
            f"Your schedule for the week of {label} is out",
            link=f"/me/{location.id}",
        )
    open_count = Shift.objects.filter(week=week, user__isnull=True).count()
    if open_count:
        for member in accounts_selectors.staff_at_location(location):
            if member.user.pk not in user_ids:
                _tell(
                    location,
                    member.user.pk,
                    f"{open_count} open shifts to pick up",
                    f"Week of {label}",
                    link=f"/me/{location.id}",
                )
    publish(
        ShiftPublished(
            organization_id=location.organization_id,
            location_id=location.id,
            week_start=week_start,
            user_ids=tuple(user_ids),
        )
    )
    return week


# --- Swaps and open shifts (STF-04) --------------------------------------------------------------


@transaction.atomic
def offer_shift(*, shift: Shift, actor: Any) -> ShiftSwap:
    shift = Shift.objects.select_for_update().get(pk=shift.pk)
    if shift.user_id != actor.pk or shift.status != ShiftStatus.PUBLISHED:
        raise errors.ValidationError(
            "You can only offer your own published shifts.", code="not_yours"
        )
    if shift.starts_at <= timezone.now():
        raise errors.InvalidTransition("That shift has started.", code="shift_started")
    if ShiftSwap.objects.filter(
        shift=shift, status__in=(SwapStatus.OFFERED, SwapStatus.CLAIMED)
    ).exists():
        raise errors.Conflict("This shift is already offered.", code="already_offered")
    return ShiftSwap.objects.create(
        organization_id=shift.organization_id,
        location_id=shift.location_id,
        shift=shift,
        offered_by=actor,
        created_by=actor,
    )


@transaction.atomic
def claim(
    *, location: Any, actor: Any, swap: ShiftSwap | None = None, shift: Shift | None = None
) -> ShiftSwap:
    """Pick up an offered shift, or an open (unassigned) published shift."""
    if swap is None:
        if shift is None:
            raise errors.ValidationError("Pick a shift.")
        shift = Shift.objects.select_for_update().get(pk=shift.pk)
        if shift.user_id is not None or shift.status != ShiftStatus.PUBLISHED:
            raise errors.InvalidTransition("That shift is not open.", code="not_open")
        if ShiftSwap.objects.filter(shift=shift, status=SwapStatus.CLAIMED).exists():
            raise errors.Conflict("Someone already asked for this shift.", code="already_claimed")
        swap = ShiftSwap(
            organization_id=location.organization_id,
            location=location,
            shift=shift,
            created_by=actor,
        )
    else:
        swap = ShiftSwap.objects.select_for_update().select_related("shift").get(pk=swap.pk)
        if swap.status != SwapStatus.OFFERED:
            raise errors.InvalidTransition("This shift was already taken.", code="already_claimed")
        if swap.offered_by_id == actor.pk:
            raise errors.ValidationError("You offered this shift.", code="own_shift")
        shift = swap.shift
    if shift.role not in accounts_selectors.roles_at_location(actor, location):
        raise errors.ValidationError("You don't work that role here.", code="wrong_role")
    swap.claimed_by = actor
    swap.status = SwapStatus.CLAIMED
    swap.save()
    for manager_id in accounts_selectors.users_with_permission(location, perms.STAFF_SCHEDULE):
        _tell(
            location,
            manager_id,
            f"{actor.full_name} wants to pick up a shift",
            link=f"/m/{location.id}/schedule",
        )
    return swap


@transaction.atomic
def decide_swap(*, swap: ShiftSwap, approve: bool, actor: Any) -> ShiftSwap:
    swap = ShiftSwap.objects.select_for_update().select_related("shift").get(pk=swap.pk)
    if swap.status != SwapStatus.CLAIMED:
        raise errors.InvalidTransition("Nothing to approve yet.", code="not_claimed")
    swap.decided_by = actor
    location = swap.shift.location
    if approve:
        shift = Shift.objects.select_for_update().get(pk=swap.shift_id)
        shift.user_id = swap.claimed_by_id
        shift.save(update_fields=["user", "updated_at"])
        swap.status = SwapStatus.APPROVED
        _tell(location, swap.claimed_by_id, "Shift pickup approved")
        _tell(location, swap.offered_by_id, "Your shift was picked up")
    else:
        swap.status = SwapStatus.DENIED if swap.offered_by_id is None else SwapStatus.OFFERED
        _tell(location, swap.claimed_by_id, "Shift pickup declined")
        if swap.offered_by_id:
            swap.claimed_by = None
    swap.save()
    return swap


@transaction.atomic
def cancel_swap(*, swap: ShiftSwap, actor: Any) -> ShiftSwap:
    swap = ShiftSwap.objects.select_for_update().get(pk=swap.pk)
    if actor.pk not in (swap.offered_by_id, swap.claimed_by_id):
        raise errors.NotFound()
    if swap.status in (SwapStatus.OFFERED, SwapStatus.CLAIMED):
        swap.status = SwapStatus.CANCELED
        swap.save()
    return swap


# --- Time clock (STF-05, J-09) -------------------------------------------------------------------


def _distance_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _check_geofence(rules: LaborSettings, lat: Decimal | None, lng: Decimal | None) -> None:
    if rules.geofence_lat is None or rules.geofence_lng is None:
        return
    if lat is None or lng is None:
        raise errors.ValidationError(
            "Turn on location to clock in from the app.", code="location_required"
        )
    if (
        _distance_m(float(lat), float(lng), float(rules.geofence_lat), float(rules.geofence_lng))
        > rules.geofence_radius_m
    ):
        raise errors.BusinessRuleViolation(
            "You need to be at the restaurant to clock in.", code="outside_geofence"
        )


@transaction.atomic
def clock_in(
    *,
    location: Any,
    user: Any,
    role: str,
    source: str,
    lat: Decimal | None = None,
    lng: Decimal | None = None,
    approval_token: str | None = None,
) -> TimeEntry:
    """Clock in by POS PIN or the Staff app (geofenced). Early or unscheduled needs approval."""
    if role not in accounts_selectors.roles_at_location(user, location):
        raise errors.ValidationError(fields={"role": ["You don't have that role here."]})
    rules = selectors.labor_settings(location)
    if source == "app":
        _check_geofence(rules, lat, lng)
    now = timezone.now()
    shift = selectors.shift_to_clock(location, user.pk, now)
    grace = timedelta(minutes=rules.early_clock_in_grace_minutes)
    approver = None
    if shift is None or now < shift.starts_at - grace:
        approver = accounts.authorize(
            location=location,
            actor=user,
            action=perms.STAFF_APPROVE_TIME,
            approval_token=approval_token,
        )
    try:
        with transaction.atomic():
            entry = TimeEntry.objects.create(
                organization_id=location.organization_id,
                location=location,
                user=user,
                role=role,
                shift=shift,
                business_day=business_day(location, now),
                clock_in=now,
                source=source,
                approved_by=approver if approver is not None and approver.pk != user.pk else None,
                created_by=user,
            )
    except IntegrityError:
        raise errors.Conflict("You are already clocked in.", code="already_clocked_in") from None
    return entry


@transaction.atomic
def clock_out(*, location: Any, user: Any) -> TimeEntry:
    entry = selectors.open_entry(location, user.pk)
    if entry is None:
        raise errors.InvalidTransition("You are not clocked in.", code="not_clocked_in")
    entry = TimeEntry.objects.select_for_update().get(pk=entry.pk)
    now = timezone.now()
    Break.objects.filter(entry=entry, ended_at__isnull=True).update(ended_at=now)
    entry.clock_out = now
    entry.save(update_fields=["clock_out", "updated_at"])
    publish(
        TimeEntryClosed(
            organization_id=location.organization_id,
            location_id=location.id,
            entry_id=entry.id,
            user_id=user.pk,
            minutes=selectors.worked_minutes(entry),
        )
    )
    return entry


@transaction.atomic
def start_break(*, location: Any, user: Any, paid: bool = False) -> Break:
    entry = selectors.open_entry(location, user.pk)
    if entry is None:
        raise errors.InvalidTransition("Clock in first.", code="not_clocked_in")
    if selectors.open_break(entry) is not None:
        raise errors.Conflict("You are already on a break.", code="on_break")
    return Break.objects.create(
        organization_id=location.organization_id, entry=entry, started_at=timezone.now(), paid=paid
    )


@transaction.atomic
def end_break(*, location: Any, user: Any) -> Break:
    entry = selectors.open_entry(location, user.pk)
    current = selectors.open_break(entry) if entry else None
    if current is None:
        raise errors.InvalidTransition("You are not on a break.", code="not_on_break")
    current.ended_at = timezone.now()
    current.save(update_fields=["ended_at", "updated_at"])
    return current


def _entry_snapshot(entry: TimeEntry) -> dict[str, Any]:
    return {
        "clock_in": entry.clock_in.isoformat(),
        "clock_out": entry.clock_out.isoformat() if entry.clock_out else None,
        "role": entry.role,
    }


@transaction.atomic
def edit_entry(*, entry: TimeEntry, data: dict[str, Any], reason: str, actor: Any) -> TimeEntry:
    """Manager edits to time are audited with before/after (STF-05)."""
    if not reason.strip():
        raise errors.ValidationError(fields={"reason": ["A reason is required."]})
    entry = TimeEntry.objects.select_for_update().get(pk=entry.pk)
    before = _entry_snapshot(entry)
    for key in ("clock_in", "clock_out", "role"):
        if key in data:
            setattr(entry, key, data[key])
    if entry.clock_out is not None and entry.clock_out <= entry.clock_in:
        raise errors.ValidationError(fields={"clock_out": ["Clock-out must be after clock-in."]})
    entry.business_day = business_day(entry.location, entry.clock_in)
    entry.edited = True
    entry.save()
    _audit(
        entry.location,
        actor,
        "staff.time_edited",
        "time_entry",
        entry.id,
        before=before,
        after=_entry_snapshot(entry),
        reason=reason,
    )
    return entry


@transaction.atomic
def add_entry(
    *,
    location: Any,
    user_id: int,
    role: str,
    clock_in: datetime,
    clock_out: datetime,
    reason: str,
    actor: Any,
) -> TimeEntry:
    """A manager adds a missed punch. Audited."""
    _member(location, user_id)
    if clock_out <= clock_in:
        raise errors.ValidationError(fields={"clock_out": ["Clock-out must be after clock-in."]})
    if not reason.strip():
        raise errors.ValidationError(fields={"reason": ["A reason is required."]})
    entry = TimeEntry.objects.create(
        organization_id=location.organization_id,
        location=location,
        user_id=user_id,
        role=role,
        business_day=business_day(location, clock_in),
        clock_in=clock_in,
        clock_out=clock_out,
        source="manager",
        approved_by=actor,
        edited=True,
        created_by=actor,
    )
    _audit(
        location,
        actor,
        "staff.time_added",
        "time_entry",
        entry.id,
        after=_entry_snapshot(entry),
        reason=reason,
    )
    return entry
