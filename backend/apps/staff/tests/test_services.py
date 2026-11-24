"""STF-01..06 acceptance criteria (services)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.files.storage import default_storage
from django.db import transaction
from freezegun import freeze_time

from apps.audit.models import AuditEntry
from apps.core import errors
from apps.notifications.models import Notification
from apps.orders.tests.factories import approval
from apps.staff import selectors, services
from apps.staff.models import Shift, ShiftStatus, SwapStatus, TimeEntry

from .factories import WEEK, at, shift, wage

pytestmark = pytest.mark.django_db

NOW = "2026-10-01 13:00:00"  # Thursday before WEEK, 09:00 New York


def titles(user):  # type: ignore[no-untyped-def]
    return list(Notification.objects.filter(user=user).values_list("title", flat=True))


# --- STF-01 employees ----------------------------------------------------------------------------


def test_stf01_wage_change_is_audited_with_before_and_after(tenant_a) -> None:
    wage(tenant_a, "server", 1500)
    wage(tenant_a, "server", 1650)
    entries = AuditEntry.objects.filter(action="staff.wage_changed").order_by("created_at")
    assert entries.count() == 2
    assert entries.last().before["hourly_rate"] == 1500
    assert entries.last().after["hourly_rate"] == 1650


def test_stf01_wage_needs_a_role_the_person_has(tenant_a) -> None:
    with pytest.raises(errors.ValidationError):
        wage(tenant_a, "server", 1500, as_role="chef")


def test_stf01_wage_rejects_float_money(tenant_a) -> None:
    with pytest.raises(errors.ValidationError):
        services.set_wage_rate(
            location=tenant_a.location,
            user_id=tenant_a.user("server").pk,
            role="server",
            hourly_rate=15.5,
            effective_from=WEEK,
            actor=tenant_a.user("gm"),  # type: ignore[arg-type]
        )


def test_stf01_documents_are_encrypted_at_rest_and_access_is_logged(tenant_a) -> None:
    secret = b"I-9 form: very private"
    doc = services.upload_document(
        location=tenant_a.location,
        user_id=tenant_a.user("cook").pk,
        name="I-9.pdf",
        content_type="application/pdf",
        data=secret,
        actor=tenant_a.user("gm"),
    )
    with default_storage.open(doc.storage_key, "rb") as fh:
        stored = fh.read()
    assert secret not in stored
    assert (
        services.read_document(location=tenant_a.location, document=doc, actor=tenant_a.user("gm"))
        == secret
    )
    actions = set(AuditEntry.objects.values_list("action", flat=True))
    assert {"staff.document_uploaded", "staff.document_viewed"} <= actions


def test_stf01_document_upload_rejects_empty_file(tenant_a) -> None:
    with pytest.raises(errors.ValidationError):
        services.upload_document(
            location=tenant_a.location,
            user_id=tenant_a.user("cook").pk,
            name="x",
            content_type="text/plain",
            data=b"",
            actor=tenant_a.user("gm"),
        )


def test_stf01_other_org_member_is_not_found(tenant_a, tenant_b) -> None:
    with pytest.raises(errors.NotFound):
        services.save_profile(
            location=tenant_a.location, user_id=tenant_b.user("server").pk, data={"phone": "1"}
        )


# --- STF-02 availability and time off ------------------------------------------------------------


def test_stf02_time_off_request_notifies_schedulers_and_approval_tells_requester(tenant_a) -> None:
    server = tenant_a.user("server")
    req = services.request_time_off(
        location=tenant_a.location, user=server, starts_on=WEEK, ends_on=WEEK + timedelta(days=1)
    )
    assert any("asked for time off" in t for t in titles(tenant_a.user("gm")))
    req = services.decide_time_off(request=req, approve=True, actor=tenant_a.user("gm"))
    assert req.status == "approved"
    assert titles(server)


def test_stf02_time_off_must_not_end_before_it_starts(tenant_a) -> None:
    with pytest.raises(errors.ValidationError):
        services.request_time_off(
            location=tenant_a.location,
            user=tenant_a.user("server"),
            starts_on=WEEK,
            ends_on=WEEK - timedelta(days=1),
        )


def test_stf02_only_pending_requests_can_be_decided(tenant_a) -> None:
    req = services.request_time_off(
        location=tenant_a.location, user=tenant_a.user("server"), starts_on=WEEK, ends_on=WEEK
    )
    services.cancel_time_off(request=req, user=tenant_a.user("server"))
    with pytest.raises(errors.InvalidTransition):
        services.decide_time_off(request=req, approve=True, actor=tenant_a.user("gm"))


# --- STF-03 scheduling ---------------------------------------------------------------------------


@freeze_time(NOW)
def test_stf03_conflicts_unavailable_time_off_overlap_rest(tenant_a) -> None:
    from datetime import time

    server = tenant_a.user("server")
    services.set_availability(
        location=tenant_a.location,
        user_id=server.pk,
        rows=[{"weekday": d, "start_time": time(10), "end_time": time(23)} for d in range(7)],
    )
    early = shift(tenant_a, "server", 0, 7, 12)  # before availability
    req = services.request_time_off(
        location=tenant_a.location,
        user=server,
        starts_on=WEEK + timedelta(days=2),
        ends_on=WEEK + timedelta(days=2),
    )
    services.decide_time_off(request=req, approve=True, actor=tenant_a.user("gm"))
    off = shift(tenant_a, "server", 2, 11, 15)
    a = shift(tenant_a, "server", 3, 11, 16)
    b = shift(tenant_a, "server", 3, 15, 20)
    late = shift(tenant_a, "server", 4, 16, 23)
    next_morning = shift(tenant_a, "server", 5, 10, 14)  # 11h after Friday close: enough rest
    closing = shift(tenant_a, "server", 5, 17, 23)  # split shift, same day
    opening = shift(tenant_a, "server", 6, 10, 14)  # 11h rest: fine
    conflicts = selectors.analyze_week(tenant_a.location, WEEK).conflicts
    assert "unavailable" in conflicts[early.id]
    assert "time_off" in conflicts[off.id]
    assert "overlap" in conflicts[a.id] and "overlap" in conflicts[b.id]
    assert late.id not in conflicts and next_morning.id not in conflicts
    assert closing.id not in conflicts and opening.id not in conflicts


@freeze_time(NOW)
def test_stf03_rest_and_overtime_and_expired_certification(tenant_a) -> None:
    cook = tenant_a.user("cook")
    services.save_certification(
        location=tenant_a.location,
        user_id=cook.pk,
        data={"name": "Food handler", "expires_on": WEEK + timedelta(days=1)},
    )
    close = shift(tenant_a, "cook", 0, 14, 23)
    reopen = shift(tenant_a, "cook", 1, 6, 15)  # 7h after close: under 10h rest
    later = [shift(tenant_a, "cook", d, 8, 17) for d in (2, 3, 4)]  # 5 x 9h = 45h > 40h
    conflicts = selectors.analyze_week(tenant_a.location, WEEK).conflicts
    assert "rest" in conflicts[close.id] and "rest" in conflicts[reopen.id]
    assert all("overtime" in c for c in conflicts.values())
    # Expires Tuesday: valid Monday and Tuesday, expired from Wednesday.
    assert "certification" not in conflicts[close.id] + conflicts[reopen.id]
    assert all("certification" in conflicts[s.id] for s in later)


@freeze_time(NOW)
def test_stf03_projected_labor_cost_and_percent_of_forecast(tenant_a) -> None:
    wage(tenant_a, "server", 1500)
    wage(tenant_a, "cook", 2000)
    shift(tenant_a, "server", 0, 10, 16, break_minutes=30)  # 5.5h * 15 = 82.50
    shift(tenant_a, "cook", 0, 10, 14)  # 4h * 20 = 80.00
    shift(tenant_a, None, 1, 10, 14)  # open shift: no cost yet
    services.set_forecast(location=tenant_a.location, week_start=WEEK, forecast_sales=100_000)
    analysis = selectors.analyze_week(tenant_a.location, WEEK)
    assert analysis.labor_cost == 8250 + 8000
    assert analysis.labor_percent_bp == 1625
    assert analysis.scheduled_minutes == 330 + 240 + 240


@freeze_time(NOW)
def test_stf03_copy_week_keeps_times_as_drafts(tenant_a) -> None:
    prior = WEEK - timedelta(days=7)
    src = services.save_shift(
        location=tenant_a.location,
        data={
            "user_id": tenant_a.user("server").pk,
            "role": "server",
            "starts_at": at(tenant_a, -7, 17),
            "ends_at": at(tenant_a, -7, 22),
        },
        actor=tenant_a.user("gm"),
    )
    services.publish_week(location=tenant_a.location, week_start=prior, actor=tenant_a.user("gm"))
    made = services.copy_week(
        location=tenant_a.location, from_week=prior, to_week=WEEK, actor=tenant_a.user("gm")
    )
    assert len(made) == 1
    assert made[0].status == ShiftStatus.DRAFT
    assert made[0].starts_at == src.starts_at + timedelta(days=7)


@freeze_time(NOW)
def test_stf03_copy_week_across_dst_keeps_wall_clock(tenant_a) -> None:
    # US DST ends 2026-11-01; copy the week of Oct 26 into Nov 2.
    services.save_shift(
        location=tenant_a.location,
        data={
            "user_id": None,
            "role": "server",
            "starts_at": at(tenant_a, 21, 17),
            "ends_at": at(tenant_a, 21, 22),
        },
        actor=tenant_a.user("gm"),
    )
    made = services.copy_week(
        location=tenant_a.location,
        from_week=date(2026, 10, 26),
        to_week=date(2026, 11, 2),
        actor=tenant_a.user("gm"),
    )
    assert made[0].starts_at.astimezone(at(tenant_a, 0, 0).tzinfo).hour == 17


@freeze_time(NOW)
def test_stf03_publish_notifies_everyone_scheduled(tenant_a) -> None:
    shift(tenant_a, "server", 0, 17, 22)
    shift(tenant_a, "cook", 0, 15, 22)
    shift(tenant_a, None, 1, 17, 22)
    services.publish_week(location=tenant_a.location, week_start=WEEK, actor=tenant_a.user("gm"))
    assert set(Shift.objects.values_list("status", flat=True)) == {ShiftStatus.PUBLISHED}
    assert any("schedule for the week" in t for t in titles(tenant_a.user("server")))
    assert any("schedule for the week" in t for t in titles(tenant_a.user("cook")))
    assert any("open shifts" in t for t in titles(tenant_a.user("host")))


@freeze_time(NOW)
def test_stf03_publish_notification_links_open_a_real_screen(tenant_a) -> None:
    """The notification link goes to the staff home, not a route the app does not have."""
    shift(tenant_a, "server", 0, 17, 22)
    shift(tenant_a, None, 1, 17, 22)
    services.publish_week(location=tenant_a.location, week_start=WEEK, actor=tenant_a.user("gm"))
    links = set(Notification.objects.values_list("link", flat=True))
    assert links == {f"/me/{tenant_a.location.id}"}


@freeze_time(NOW)
def test_stf03_editing_a_published_shift_tells_the_person(tenant_a) -> None:
    s = shift(tenant_a, "server", 0, 17, 22)
    services.publish_week(location=tenant_a.location, week_start=WEEK, actor=tenant_a.user("gm"))
    Notification.objects.all().delete()
    services.save_shift(
        location=tenant_a.location,
        shift=s,
        data={"ends_at": at(tenant_a, 0, 23)},
        actor=tenant_a.user("gm"),
    )
    assert titles(tenant_a.user("server")) == ["Your schedule changed"]


def test_stf03_shift_must_end_after_start_and_fit_role(tenant_a) -> None:
    with pytest.raises(errors.ValidationError):
        shift(tenant_a, "server", 0, 17, 17)
    with pytest.raises(errors.ValidationError):
        shift(tenant_a, "server", 0, 10, 14, as_role="chef")


# --- STF-04 swaps --------------------------------------------------------------------------------


@freeze_time(NOW)
def test_stf04_offer_claim_approve_reassigns_shift(tenant_a) -> None:
    from apps.accounts import services as accounts

    other = accounts.create_user(email="s2@a.test", full_name="Second Server")
    accounts.grant_role(
        user=other, organization=tenant_a.org, role="server", location=tenant_a.location
    )
    s = shift(tenant_a, "server", 1, 17, 22)
    services.publish_week(location=tenant_a.location, week_start=WEEK, actor=tenant_a.user("gm"))
    swap = services.offer_shift(shift=s, actor=tenant_a.user("server"))
    with pytest.raises(errors.ValidationError):
        services.claim(location=tenant_a.location, actor=tenant_a.user("server"), swap=swap)
    with pytest.raises(errors.ValidationError):  # cooks can't take server shifts
        services.claim(location=tenant_a.location, actor=tenant_a.user("cook"), swap=swap)
    swap = services.claim(location=tenant_a.location, actor=other, swap=swap)
    with pytest.raises(errors.InvalidTransition):  # first claim wins
        services.claim(location=tenant_a.location, actor=other, swap=swap)
    swap = services.decide_swap(swap=swap, approve=True, actor=tenant_a.user("gm"))
    s.refresh_from_db()
    assert swap.status == SwapStatus.APPROVED and s.user_id == other.pk
    assert "Shift pickup approved" in titles(other)


@freeze_time(NOW)
def test_stf04_open_shift_pickup_and_denial(tenant_a) -> None:
    s = shift(tenant_a, None, 1, 17, 22)
    with pytest.raises(errors.InvalidTransition):  # drafts aren't open to staff
        services.claim(location=tenant_a.location, actor=tenant_a.user("server"), shift=s)
    services.publish_week(location=tenant_a.location, week_start=WEEK, actor=tenant_a.user("gm"))
    swap = services.claim(location=tenant_a.location, actor=tenant_a.user("server"), shift=s)
    swap = services.decide_swap(swap=swap, approve=False, actor=tenant_a.user("gm"))
    s.refresh_from_db()
    assert swap.status == SwapStatus.DENIED and s.user_id is None


@freeze_time(NOW)
def test_stf04_cannot_offer_a_started_or_someone_elses_shift(tenant_a) -> None:
    s = shift(tenant_a, "server", 1, 17, 22)
    services.publish_week(location=tenant_a.location, week_start=WEEK, actor=tenant_a.user("gm"))
    with pytest.raises(errors.ValidationError):
        services.offer_shift(shift=s, actor=tenant_a.user("host"))
    with freeze_time("2026-10-06 22:00:00"), pytest.raises(errors.InvalidTransition):
        services.offer_shift(shift=s, actor=tenant_a.user("server"))


# --- STF-05 time clock ---------------------------------------------------------------------------


def _scheduled(tenant, role="server"):  # type: ignore[no-untyped-def]
    s = shift(tenant, role, 0, 9, 17)
    services.publish_week(location=tenant.location, week_start=WEEK, actor=tenant.user("gm"))
    return s


def test_stf05_clock_in_on_schedule_and_twice_is_rejected(tenant_a) -> None:
    with freeze_time("2026-10-01 12:00:00"):
        _scheduled(tenant_a)
    server = tenant_a.user("server")
    with freeze_time("2026-10-05 12:57:00"):  # 08:57 local, within 5 min grace
        entry = services.clock_in(
            location=tenant_a.location, user=server, role="server", source="pos"
        )
        assert entry.shift is not None and entry.approved_by is None
        with pytest.raises(errors.Conflict):
            services.clock_in(location=tenant_a.location, user=server, role="server", source="pos")


def test_stf05_early_or_unscheduled_clock_in_needs_manager_approval(tenant_a) -> None:
    with freeze_time("2026-10-01 12:00:00"):
        _scheduled(tenant_a)
    server = tenant_a.user("server")
    with freeze_time("2026-10-05 12:30:00"):  # 30 min early
        with pytest.raises(errors.PermissionDenied):
            services.clock_in(location=tenant_a.location, user=server, role="server", source="pos")
        token = approval(tenant_a, "staff.approve_time")
        entry = services.clock_in(
            location=tenant_a.location,
            user=server,
            role="server",
            source="pos",
            approval_token=token,
        )
    assert entry.approved_by == tenant_a.user("shift_manager")
    with freeze_time("2026-10-05 12:30:00"), pytest.raises(errors.PermissionDenied):
        services.clock_in(
            location=tenant_a.location, user=tenant_a.user("host"), role="host", source="pos"
        )


def test_stf05_app_clock_in_is_geofenced(tenant_a) -> None:
    services.update_labor_settings(
        location=tenant_a.location,
        data={
            "geofence_lat": Decimal("40.741895"),
            "geofence_lng": Decimal("-73.989308"),
            "geofence_radius_m": 150,
        },
        actor=tenant_a.user("gm"),
    )
    with freeze_time("2026-10-01 12:00:00"):
        _scheduled(tenant_a)
    server = tenant_a.user("server")
    with freeze_time("2026-10-05 13:00:00"):
        with pytest.raises(errors.ValidationError):
            services.clock_in(location=tenant_a.location, user=server, role="server", source="app")
        with pytest.raises(errors.BusinessRuleViolation):  # ~1.1 km away
            services.clock_in(
                location=tenant_a.location,
                user=server,
                role="server",
                source="app",
                lat=Decimal("40.751895"),
                lng=Decimal("-73.989308"),
            )
        entry = services.clock_in(
            location=tenant_a.location,
            user=server,
            role="server",
            source="app",
            lat=Decimal("40.742"),
            lng=Decimal("-73.9894"),
        )
    assert entry.source == "app"


def test_stf05_breaks_and_worked_minutes(tenant_a) -> None:
    with freeze_time("2026-10-01 12:00:00"):
        _scheduled(tenant_a)
    server, loc = tenant_a.user("server"), tenant_a.location
    with freeze_time("2026-10-05 13:00:00"):
        services.clock_in(location=loc, user=server, role="server", source="pos")
    with freeze_time("2026-10-05 17:00:00"):
        services.start_break(location=loc, user=server)
        with pytest.raises(errors.Conflict):
            services.start_break(location=loc, user=server)
    with freeze_time("2026-10-05 17:30:00"):
        services.end_break(location=loc, user=server)
    with freeze_time("2026-10-05 21:00:00"):
        entry = services.clock_out(location=loc, user=server)
        with pytest.raises(errors.InvalidTransition):
            services.clock_out(location=loc, user=server)
    assert selectors.worked_minutes(entry) == 8 * 60 - 30


def test_stf05_manager_edits_are_audited_with_reason(tenant_a) -> None:
    loc = tenant_a.location
    entry = services.add_entry(
        location=loc,
        user_id=tenant_a.user("cook").pk,
        role="cook",
        clock_in=at(tenant_a, 0, 9),
        clock_out=at(tenant_a, 0, 17),
        reason="Forgot to punch",
        actor=tenant_a.user("gm"),
    )
    with pytest.raises(errors.ValidationError):
        services.edit_entry(
            entry=entry,
            data={"clock_out": at(tenant_a, 0, 18)},
            reason=" ",
            actor=tenant_a.user("gm"),
        )
    services.edit_entry(
        entry=entry,
        data={"clock_out": at(tenant_a, 0, 18)},
        reason="Stayed late",
        actor=tenant_a.user("gm"),
    )
    edit = AuditEntry.objects.get(action="staff.time_edited")
    assert edit.reason == "Stayed late"
    assert edit.before["clock_out"] != edit.after["clock_out"]
    assert AuditEntry.objects.filter(action="staff.time_added").exists()


def test_stf05_one_open_entry_per_person_under_concurrency(tenant_a) -> None:
    loc, cook = tenant_a.location, tenant_a.user("cook")
    services.add_entry(
        location=loc,
        user_id=cook.pk,
        role="cook",
        clock_in=at(tenant_a, 0, 9),
        clock_out=at(tenant_a, 0, 10),
        reason="x",
        actor=tenant_a.user("gm"),
    )
    TimeEntry.objects.create(
        organization_id=loc.organization_id,
        location=loc,
        user=cook,
        role="cook",
        business_day=WEEK,
        clock_in=at(tenant_a, 0, 11),
        source="pos",
    )
    from django.db import IntegrityError

    with pytest.raises(IntegrityError), transaction.atomic():
        TimeEntry.objects.create(
            organization_id=loc.organization_id,
            location=loc,
            user=cook,
            role="cook",
            business_day=WEEK,
            clock_in=at(tenant_a, 0, 12),
            source="pos",
        )


# --- STF-06 hours and overtime -------------------------------------------------------------------


def _work(tenant, role, day, start, end):  # type: ignore[no-untyped-def]
    return services.add_entry(
        location=tenant.location,
        user_id=tenant.user(role).pk,
        role=role,
        clock_in=at(tenant, day, start),
        clock_out=at(tenant, day, end),
        reason="test",
        actor=tenant.user("gm"),
    )


def test_stf06_weekly_overtime_after_40_hours(tenant_a) -> None:
    wage(tenant_a, "cook", 2000)
    for d in range(5):
        _work(tenant_a, "cook", d, 8, 17)  # 9h x 5 = 45h
    (row,) = selectors.timesheet(tenant_a.location, WEEK)
    assert row.regular_minutes == 40 * 60 and row.overtime_minutes == 5 * 60
    assert row.regular_pay == 80_000
    assert row.overtime_pay == 15_000  # 5h x $20 x 1.5
    assert row.total_pay == 95_000


def test_stf06_daily_overtime_when_configured(tenant_a) -> None:
    services.update_labor_settings(
        location=tenant_a.location,
        data={"daily_overtime_hours": Decimal("8")},
        actor=tenant_a.user("gm"),
    )
    wage(tenant_a, "cook", 2000)
    _work(tenant_a, "cook", 0, 8, 14)
    _work(tenant_a, "cook", 0, 15, 19)  # 10h on Monday: 2h daily OT
    (row,) = selectors.timesheet(tenant_a.location, WEEK)
    assert (row.regular_minutes, row.overtime_minutes) == (480, 120)
    assert row.days == {WEEK.isoformat(): 600}


def test_stf06_rounding_of_odd_minutes(tenant_a) -> None:
    wage(tenant_a, "cook", 1333)
    services.add_entry(
        location=tenant_a.location,
        user_id=tenant_a.user("cook").pk,
        role="cook",
        clock_in=at(tenant_a, 0, 9),
        clock_out=at(tenant_a, 0, 9, 7),
        reason="x",
        actor=tenant_a.user("gm"),
    )
    (row,) = selectors.timesheet(tenant_a.location, WEEK)
    assert row.regular_pay == 156  # 1333 * 7/60 = 155.5 -> half-up
