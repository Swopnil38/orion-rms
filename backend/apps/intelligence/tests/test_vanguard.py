"""AI-VANGUARD / STF-07: draft schedule from forecast × labor standards, and staffing warnings."""

from __future__ import annotations

from datetime import time, timedelta
from itertools import count

import pytest
from freezegun import freeze_time

from apps.accounts import permissions as perms
from apps.accounts import services as accounts
from apps.core import errors
from apps.intelligence import services, tasks
from apps.intelligence.models import Recommendation
from apps.intelligence.vanguard import schedule as vanguard
from apps.staff import selectors as staff_selectors
from apps.staff import services as staff
from apps.staff.models import Shift
from apps.staff.tests.factories import WEEK, at, shift

from .factories import forecast

pytestmark = pytest.mark.django_db

TUE, WED = WEEK + timedelta(days=1), WEEK + timedelta(days=2)
_n = count(1)


def dinner(tenant, day, covers=30):  # type: ignore[no-untyped-def]
    """Hourly forecast for the 17:00-22:00 service: peak ``covers``."""
    for hour in range(17, 22):
        forecast(tenant, "covers", day, covers, hour=hour)


def more_servers(tenant, n):  # type: ignore[no-untyped-def]
    out = []
    for _ in range(n):
        i = next(_n)
        u = accounts.create_user(
            email=f"srv{i}@x.test", full_name=f"Server {i}", password="pw-pw-pw-pw-1"
        )
        accounts.grant_role(
            user=u, organization=tenant.org, role="server", location=tenant.location
        )
        out.append(u)
    return out


def settings(tenant, **data):  # type: ignore[no-untyped-def]
    staff.update_labor_settings(location=tenant.location, data=data, actor=tenant.user("gm"))


def draft(tenant, role="server"):  # type: ignore[no-untyped-def]
    return [s for s in vanguard.draft_week(tenant.location, WEEK) if s.need.role == role]


def test_stf07_headcount_is_peak_covers_over_covers_per_hour_with_minimums(tenant_a) -> None:
    dinner(tenant_a, TUE, 30)
    more_servers(tenant_a, 3)
    rules = staff_selectors.labor_settings(tenant_a.location)
    needs = {n.role: n for n in vanguard.needs_for(tenant_a.location, [TUE, WED], rules)}
    assert needs["server"].headcount == 3  # 30 / 12 rounded up
    assert needs["cook"].headcount == 2  # 30 / 20 rounded up
    assert needs["server"].daypart.name == "dinner"
    assert all(n.day == TUE for n in needs.values())  # Wednesday has no forecast: closed


def test_stf07_draft_assigns_eligible_people_and_leaves_gaps_open_with_reasons(tenant_a) -> None:
    dinner(tenant_a, TUE, 30)  # 3 servers needed, only 1 exists
    slots = draft(tenant_a)
    assert len(slots) == 3
    assert sum(1 for s in slots if s.user_id == tenant_a.user("server").pk) == 1
    open_slots = [s for s in slots if s.user_id is None]
    assert len(open_slots) == 2 and all(s.why_open for s in open_slots)


def test_stf07_never_schedules_during_approved_time_off(tenant_a) -> None:
    dinner(tenant_a, TUE, 10)
    more_servers(tenant_a, 1)
    server = tenant_a.user("server")
    req = staff.request_time_off(
        location=tenant_a.location, user=server, starts_on=TUE, ends_on=TUE
    )
    staff.decide_time_off(request=req, approve=True, actor=tenant_a.user("gm"))
    (slot,) = draft(tenant_a)
    assert slot.user_id is not None and slot.user_id != server.pk


def test_stf07_respects_availability_windows(tenant_a) -> None:
    dinner(tenant_a, TUE, 10)
    server = tenant_a.user("server")
    staff.set_availability(
        location=tenant_a.location,
        user_id=server.pk,
        rows=[{"weekday": TUE.weekday(), "start_time": time(9), "end_time": time(15)}],
    )
    (slot,) = draft(tenant_a)
    assert slot.user_id is None and "not available" in slot.why_open


def test_stf07_respects_minimum_rest(tenant_a) -> None:
    settings(tenant_a, min_rest_hours="20")
    dinner(tenant_a, WED, 10)
    shift(tenant_a, "server", 1, 17, 22)  # Tuesday dinner ends 22:00; Wed 17:00 is 19 h later
    (slot,) = draft(tenant_a)
    assert slot.user_id is None and "needs rest" in slot.why_open
    settings(tenant_a, min_rest_hours="10")
    (slot,) = draft(tenant_a)
    assert slot.user_id == tenant_a.user("server").pk


def test_stf07_respects_the_weekly_overtime_cap(tenant_a) -> None:
    settings(tenant_a, weekly_overtime_hours="8")
    dinner(tenant_a, TUE, 10)
    dinner(tenant_a, WED, 10)
    slots = draft(tenant_a)  # one server, 5 h per dinner: the second would reach 10 h
    assert [s.user_id is not None for s in slots] == [True, False]
    assert "overtime" in slots[1].why_open


def test_stf07_required_certification_must_be_held_and_unexpired(tenant_a) -> None:
    dinner(tenant_a, TUE, 10)
    rules = dict(staff_selectors.labor_settings(tenant_a.location).labor_standards)
    rules["roles"] = {
        **rules["roles"],
        "server": {**rules["roles"]["server"], "certification": "Alcohol"},
    }
    settings(tenant_a, labor_standards=rules)
    server = tenant_a.user("server")
    (slot,) = draft(tenant_a)
    assert slot.user_id is None and "no valid Alcohol" in slot.why_open
    staff.save_certification(
        location=tenant_a.location,
        user_id=server.pk,
        data={"name": "Alcohol", "expires_on": TUE - timedelta(days=1)},
    )
    assert draft(tenant_a)[0].user_id is None  # expired
    staff.save_certification(
        location=tenant_a.location,
        user_id=server.pk,
        data={"name": "Alcohol", "expires_on": TUE + timedelta(days=30)},
    )
    assert draft(tenant_a)[0].user_id == server.pk


def test_stf07_existing_shifts_count_towards_the_need(tenant_a) -> None:
    dinner(tenant_a, TUE, 10)
    shift(tenant_a, "server", 1, 17, 22)
    assert draft(tenant_a) == []


def test_stf07_draft_recommendation_explains_itself_and_dedupes(tenant_a) -> None:
    dinner(tenant_a, TUE, 30)
    assert vanguard.generate_draft_schedule(tenant_a.location, WEEK) == 1
    vanguard.generate_draft_schedule(tenant_a.location, WEEK)
    rec = Recommendation.objects.get(kind="vanguard.draft_schedule")
    assert Recommendation.objects.filter(kind="vanguard.draft_schedule").count() == 1
    assert (
        rec.view_permission == perms.STAFF_SCHEDULE and rec.model_version == vanguard.MODEL_VERSION
    )
    assert "covers" in rec.explanation and "left open" in rec.explanation
    assert rec.dedupe_key == f"vanguard:draft:{WEEK.isoformat()}"
    assert {s["role"] for s in rec.payload["shifts"]} >= {"server", "cook"}


def test_stf07_approving_creates_draft_shifts_only_and_needs_schedule_permission(tenant_a) -> None:
    dinner(tenant_a, TUE, 10)
    vanguard.generate_draft_schedule(tenant_a.location, WEEK)
    rec = Recommendation.objects.get(kind="vanguard.draft_schedule")
    with pytest.raises(errors.PermissionDenied):
        services.approve(recommendation=rec, actor=tenant_a.user("server"))
    assert not Shift.objects.exists()
    done = services.approve(recommendation=rec, actor=tenant_a.user("gm"))
    assert done.status == "approved"
    shifts = Shift.objects.filter(location=tenant_a.location)
    assert shifts.count() == len(rec.payload["shifts"])
    assert all(s.status == "draft" and s.created_by == tenant_a.user("gm") for s in shifts)
    week = staff_selectors.get_week(tenant_a.location, WEEK)
    assert week is not None and week.published_at is None


def test_stf07_no_draft_for_a_published_week(tenant_a) -> None:
    dinner(tenant_a, TUE, 10)
    shift(tenant_a, "gm", 1, 10, 12)
    staff.publish_week(location=tenant_a.location, week_start=WEEK, actor=tenant_a.user("gm"))
    assert vanguard.generate_draft_schedule(tenant_a.location, WEEK) == 0


def test_stf07_draft_api_is_tenant_isolated_and_permissioned(
    tenant_a, tenant_b, client_for
) -> None:  # type: ignore[no-untyped-def]
    dinner(tenant_a, TUE, 10)
    vanguard.generate_draft_schedule(tenant_a.location, WEEK)
    url = f"/api/v1/locations/{tenant_a.location.id}/alerts"
    mine = client_for(tenant_a.user("gm")).get(url)
    assert mine.status_code == 200 and "vanguard.draft_schedule" in str(mine.json())
    assert client_for(tenant_b.user("gm")).get(url).status_code in (403, 404)
    assert "vanguard.draft_schedule" not in str(
        client_for(tenant_a.user("server")).get(url).content
    )


def published_week(tenant, servers):  # type: ignore[no-untyped-def]
    for i in range(servers):
        user = tenant.user("server") if i == 0 else more_servers(tenant, 1)[0]
        staff.save_shift(
            location=tenant.location,
            data={
                "user_id": user.pk,
                "role": "server",
                "starts_at": at(tenant, 1, 17),
                "ends_at": at(tenant, 1, 22),
            },
            actor=tenant.user("gm"),
        )
    staff.publish_week(location=tenant.location, week_start=WEEK, actor=tenant.user("gm"))


def test_stf07_warns_when_published_schedule_is_20_percent_under_need(tenant_a) -> None:
    dinner(tenant_a, TUE, 36)  # 3 servers needed, 1 scheduled
    published_week(tenant_a, 1)
    assert vanguard.staffing_warnings(tenant_a.location, WEEK) >= 1
    rec = Recommendation.objects.get(kind="vanguard.understaffed", dedupe_key__endswith=":dinner")
    assert "understaffed" in rec.title and rec.severity == "warning"
    assert (
        rec.evidence["short_bp"] >= 2000 and "server 1.0 scheduled vs 3 needed" in rec.explanation
    )
    assert f"vanguard:understaffed:{TUE.isoformat()}:dinner" == rec.dedupe_key


def test_stf07_no_warning_when_close_to_need_or_unpublished(tenant_a) -> None:
    dinner(tenant_a, TUE, 12)  # 1 server needed
    shift(tenant_a, "cook", 1, 17, 22)
    shift(tenant_a, "host", 1, 17, 22)
    published_week(tenant_a, 1)
    assert vanguard.staffing_warnings(tenant_a.location, WEEK) == 0
    assert not Recommendation.objects.filter(kind="vanguard.understaffed").exists()


def test_stf07_beat_tasks_are_guarded_per_location_and_day(tenant_a) -> None:
    with freeze_time("2026-10-05 15:00:00"):
        first = tasks.run_atlas()
        assert tasks.run_atlas() == 0  # same location and day: skipped
        tasks.run_weekly_schedule()
        assert tasks.run_weekly_schedule() == 0
    assert first >= 0
