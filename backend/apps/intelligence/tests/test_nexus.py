"""AI-NEXUS v1 / KDS-07: cook-time tracking, station load, late tickets and course pacing."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from django.core.cache import cache
from django.utils import timezone
from freezegun import freeze_time

from apps.accounts import permissions as perms
from apps.core import errors
from apps.intelligence import selectors, services, tasks
from apps.intelligence.models import RecommendationStatus
from apps.intelligence.nexus import rules as nexus
from apps.kitchen import selectors as kitchen_selectors
from apps.kitchen import services as kitchen
from apps.kitchen.tests.factories import make_stations
from apps.menu.tests.factories import make_menu, option
from apps.orders import selectors as orders_selectors
from apps.orders import services as orders

pytestmark = pytest.mark.django_db

START = "2026-10-05 18:00:00"
KITCHEN = {perms.KITCHEN_VIEW, perms.ORDERS_CREATE}


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    cache.clear()


@pytest.fixture
def menu(tenant_a):  # type: ignore[no-untyped-def]
    return make_menu(tenant_a)


def burger(menu: Any, **extra: Any) -> dict[str, Any]:
    return {
        "item_id": menu.burger.id,
        "modifiers": [{"option_id": str(option(menu.temp, "Medium rare").id)}],
        **extra,
    }


def open_and_send(tenant, capture, *lines, hold=(), table="12"):  # type: ignore[no-untyped-def]
    server = tenant.user("server")
    with capture(execute=True):
        check = orders.open_check(location=tenant.location, actor=server, table_label=table)
        check = orders.add_items(check=check, items=list(lines), actor=server)
        for course in hold:
            check = orders.hold_course(check=check, course=course)
        check = orders.send_items(check=check, actor=server)
    return check


def tickets_for(check: Any, station: Any) -> list[Any]:
    return [t for t in kitchen_selectors.station_board(station) if t.check_ref_id == check.id]


def bump_all(check: Any, station: Any, capture: Any) -> None:
    with capture(execute=True):
        for t in tickets_for(check, station):
            kitchen.bump_ticket(ticket=t)


def cooked(tenant, menu, capture, frozen, minutes, station):  # type: ignore[no-untyped-def]
    """One burger sent now and bumped ``minutes`` later at ``station``."""
    check = open_and_send(tenant, capture, burger(menu))
    frozen.tick(timedelta(minutes=minutes))
    bump_all(check, station, capture)
    return check


# --- Cook-time tracking ------------------------------------------------------------------------


def test_nexus_cook_time_is_a_rolling_median_per_item(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a)
    cap = django_capture_on_commit_callbacks
    with freeze_time("2026-09-01 18:00:00") as frozen:  # older than the 28-day window
        cooked(tenant_a, menu, cap, frozen, 60, st["grill"])
    with freeze_time(START) as frozen:
        for minutes in (10, 12, 20):
            cooked(tenant_a, menu, cap, frozen, minutes, st["grill"])
        rows = {r.name: r for r in nexus.cook_times(tenant_a.location, timezone.now())}
    burger_row = rows["Burger"]
    assert burger_row.samples == 3  # the 60-minute one from September is outside the window
    assert burger_row.median_seconds == 12 * 60
    est = nexus.Estimates({burger_row.item_id: burger_row})
    assert est.seconds(menu.burger.id, "main") == 12 * 60
    assert "median of 3" in est.basis(menu.burger.id)


def test_nexus_no_history_falls_back_to_course_defaults(tenant_a, menu) -> None:
    est = nexus.estimates(tenant_a.location, datetime.fromisoformat(START + "+00:00"))
    assert est.measured == {}
    assert est.seconds(menu.burger.id, "main") == nexus.DEFAULT_COOK_SECONDS["main"]
    assert est.seconds(menu.fries.id, "starter") == nexus.DEFAULT_COOK_SECONDS["starter"]
    assert est.seconds(None, "unknown") == nexus.FALLBACK_COOK_SECONDS
    assert est.basis(menu.burger.id) == "default for the course"


def test_nexus_too_few_samples_use_the_default(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a)
    with freeze_time(START) as frozen:
        cooked(tenant_a, menu, django_capture_on_commit_callbacks, frozen, 30, st["grill"])
        est = nexus.estimates(tenant_a.location, timezone.now())
    assert est.measured[menu.burger.id].samples == 1
    assert est.seconds(menu.burger.id, "main") == nexus.DEFAULT_COOK_SECONDS["main"]


# --- Station load ------------------------------------------------------------------------------


def test_kds07_station_load_counts_open_tickets_items_and_minutes_left(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a)
    cap = django_capture_on_commit_callbacks
    with freeze_time(START) as frozen:
        open_and_send(tenant_a, cap, burger(menu, quantity=2), {"item_id": menu.fries.id})
        frozen.tick(timedelta(minutes=4))
        open_and_send(tenant_a, cap, burger(menu))
        loads = {x.name: x for x in nexus.station_load(tenant_a.location, timezone.now())}
    assert "Expo" not in loads
    grill = loads["Grill"]
    assert grill.open_tickets == 2 and grill.pending_items == 3
    # Burgers take the 14 min default: 10 min left on the first ticket, 14 on the second.
    assert grill.estimated_minutes == 24
    assert loads["Fry"].open_tickets == 1 and loads["Fry"].estimated_minutes == 4
    assert loads["Bar"].open_tickets == 0 and loads["Bar"].estimated_minutes == 0
    assert grill.late == []  # 14 min < the 15 min (red) target


def test_kds07_station_load_with_no_tickets_is_zero(tenant_a) -> None:
    make_stations(tenant_a)
    loads = nexus.station_load(tenant_a.location, datetime.fromisoformat(START + "+00:00"))
    assert {x.name for x in loads} == {"Grill", "Fry", "Bar"}
    assert all(x.open_tickets == 0 and x.estimated_minutes == 0 for x in loads)


def test_kds07_load_change_is_broadcast_once(tenant_a, menu, django_capture_on_commit_callbacks):  # type: ignore[no-untyped-def]
    make_stations(tenant_a)
    now = datetime.fromisoformat(START + "+00:00")
    loads = nexus.station_load(tenant_a.location, now)
    assert nexus.broadcast_load_if_changed(tenant_a.location, loads) is True
    assert nexus.broadcast_load_if_changed(tenant_a.location, loads) is False
    open_and_send(tenant_a, django_capture_on_commit_callbacks, burger(menu))
    loads = nexus.station_load(tenant_a.location, now)
    assert nexus.broadcast_load_if_changed(tenant_a.location, loads) is True


# --- Late tickets ------------------------------------------------------------------------------


def tight_grill(tenant: Any) -> Any:
    st = make_stations(tenant)
    return kitchen.save_station(
        location=tenant.location,
        station=st["grill"],
        data={"amber_after": 60, "orange_after": 120, "red_after": 600},  # 10 min target
    )


def test_kds07_ticket_that_will_miss_its_target_raises_one_alert(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    tight_grill(tenant_a)
    with freeze_time(START) as frozen:
        check = open_and_send(tenant_a, django_capture_on_commit_callbacks, burger(menu))
        now = timezone.now()
        assert nexus.generate(tenant_a.location, now) == 1
        nexus.generate(tenant_a.location, now + timedelta(seconds=30))
        # Deduplicated per ticket: the second run refreshes the same alert.
        rec = selectors.feed(tenant_a.location, KITCHEN).get(kind="nexus.ticket_late")
    assert rec.domain == "nexus" and rec.severity == "warning"
    assert rec.view_permission == perms.KITCHEN_VIEW
    assert rec.evidence["check_id"] == str(check.id)
    assert "10 min target" in rec.title
    assert "4 min past" in rec.explanation  # 14 min estimate vs a 10 min target
    assert rec.expires_at is not None


def test_kds07_on_time_ticket_raises_no_alert(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    make_stations(tenant_a)  # 15 min target, 14 min burger
    with freeze_time(START) as frozen:
        open_and_send(tenant_a, django_capture_on_commit_callbacks, burger(menu))
        assert nexus.generate(tenant_a.location, timezone.now()) == 0
        frozen.tick(timedelta(minutes=16))  # now past the target and still not bumped
        assert nexus.generate(tenant_a.location, timezone.now()) == 1


def test_kds07_late_alert_expires_when_the_ticket_is_bumped(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    grill = tight_grill(tenant_a)
    with freeze_time(START) as frozen:
        check = open_and_send(tenant_a, django_capture_on_commit_callbacks, burger(menu))
        nexus.generate(tenant_a.location, timezone.now())
        bump_all(check, grill, django_capture_on_commit_callbacks)
        assert not selectors.feed(tenant_a.location, KITCHEN).filter(kind="nexus.ticket_late")
    rec = selectors.recommendations(tenant_a.location).get(kind="nexus.ticket_late")
    assert rec.status == RecommendationStatus.EXPIRED


def test_kds07_late_alert_not_visible_without_kitchen_view(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    tight_grill(tenant_a)
    with freeze_time(START) as frozen:
        open_and_send(tenant_a, django_capture_on_commit_callbacks, burger(menu))
        nexus.generate(tenant_a.location, timezone.now())
        assert not selectors.feed(tenant_a.location, {perms.REPORTS_VIEW}).exists()


# --- Course pacing -----------------------------------------------------------------------------


def starter_then_main(tenant, menu, capture):  # type: ignore[no-untyped-def]
    """Fries (starter) sent now; burger (main) held."""
    return open_and_send(
        tenant, capture, {"item_id": menu.fries.id}, burger(menu), hold=("main",)
    )


def test_kds07_pacing_suggests_firing_the_next_course_to_land_as_guests_finish(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    make_stations(tenant_a)
    with freeze_time(START) as frozen:
        check = starter_then_main(tenant_a, menu, django_capture_on_commit_callbacks)
        t0 = timezone.now()
        [s] = nexus.pacing(tenant_a.location, t0)
    # Starter ready at +8 (default), eaten by +23; the burger takes 14: fire at +9.
    assert s.check_id == check.id and s.course == "main" and s.after_course == "starter"
    assert s.next_cook_seconds == 14 * 60 and s.eat_seconds == 15 * 60
    assert s.due is False
    assert s.fire_at == datetime(2026, 10, 5, 18, 9, tzinfo=UTC)
    assert "Fire mains at" in s.explanation and "Burger" in s.explanation


def test_kds07_pacing_is_due_at_fire_time_and_uses_actual_ready_time(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    st = make_stations(tenant_a)
    cap = django_capture_on_commit_callbacks
    with freeze_time(START) as frozen:
        check = starter_then_main(tenant_a, menu, cap)
        frozen.tick(timedelta(minutes=3))
        bump_all(check, st["fry"], cap)  # starters out at +3 instead of +8
        [s] = nexus.pacing(tenant_a.location, timezone.now())
        # +3 ready, eaten by +18, burger 14 min: fire at +4.
        assert s.fire_at == datetime(2026, 10, 5, 18, 4, tzinfo=UTC)
        assert s.due is True  # within the one-minute leeway
        assert "were ready" in s.explanation


def test_kds07_no_pacing_without_a_course_in_flight_or_waiting(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    make_stations(tenant_a)
    cap = django_capture_on_commit_callbacks
    with freeze_time(START) as frozen:
        open_and_send(tenant_a, cap, {"item_id": menu.fries.id}, burger(menu))  # all sent
        server = tenant_a.user("server")
        with cap(execute=True):
            held = orders.open_check(location=tenant_a.location, actor=server)
            held = orders.add_items(check=held, items=[burger(menu)], actor=server)
            orders.hold_course(check=held, course="main")  # nothing in flight yet
        assert nexus.pacing(tenant_a.location, timezone.now()) == []


def test_kds07_pacing_skips_a_course_with_a_fire_at_time(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    make_stations(tenant_a)
    with freeze_time(START) as frozen:
        check = starter_then_main(tenant_a, menu, django_capture_on_commit_callbacks)
        orders.hold_course(
            check=check, course="main", fire_at=timezone.now() + timedelta(minutes=30)
        )
        assert nexus.pacing(tenant_a.location, timezone.now()) == []


def test_kds07_due_pacing_becomes_an_approvable_fire_course_recommendation(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    make_stations(tenant_a)
    cap = django_capture_on_commit_callbacks
    with freeze_time(START) as frozen:
        check = starter_then_main(tenant_a, menu, cap)
        assert nexus.generate(tenant_a.location, timezone.now()) == 0  # not due yet
        frozen.tick(timedelta(minutes=9))
        assert nexus.generate(tenant_a.location, timezone.now()) == 1
        rec = selectors.feed(tenant_a.location, KITCHEN).get(kind="nexus.fire_course")
        assert rec.payload == {"check_id": str(check.id), "course": "main"}
        assert rec.view_permission == perms.ORDERS_CREATE
        assert rec.expires_at == timezone.now() + nexus.FIRE_SUGGESTION_TTL
        with pytest.raises(errors.PermissionDenied):
            services.approve(recommendation=rec, actor=tenant_a.user("cook"))
        with cap(execute=True):
            rec = services.approve(recommendation=rec, actor=tenant_a.user("shift_manager"))
    assert rec.status == RecommendationStatus.APPROVED
    assert rec.result == {"check_id": str(check.id), "course": "main", "fired_items": 1}
    items = orders_selectors.active_items(orders_selectors.get_check(tenant_a.location, check.id))
    assert {i.status for i in items} == {"sent"}


def test_kds07_fire_course_recommendation_expires_once_fired_by_hand(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    make_stations(tenant_a)
    cap = django_capture_on_commit_callbacks
    with freeze_time(START) as frozen:
        check = starter_then_main(tenant_a, menu, cap)
        frozen.tick(timedelta(minutes=9))
        nexus.generate(tenant_a.location, timezone.now())
        rec = selectors.feed(tenant_a.location, KITCHEN).get(kind="nexus.fire_course")
        with cap(execute=True):
            orders.fire_course(check=check, course="main", actor=tenant_a.user("server"))
        with pytest.raises(errors.BusinessRuleViolation):
            services.approve(recommendation=rec, actor=tenant_a.user("gm"))
        nexus.generate(tenant_a.location, timezone.now())
    rec.refresh_from_db()
    assert rec.status == RecommendationStatus.EXPIRED


def test_kds07_live_task_runs_once_per_minute(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    tight_grill(tenant_a)
    with freeze_time(START):
        open_and_send(tenant_a, django_capture_on_commit_callbacks, burger(menu))
        assert tasks.run_live_rules() == 1
        assert tasks.run_live_rules() == 0  # guarded for this minute
    assert selectors.recommendations(tenant_a.location).filter(kind="nexus.ticket_late").count()


# --- API ---------------------------------------------------------------------------------------


def test_kds07_api_load_pacing_and_cook_times_for_kitchen_roles(
    tenant_a, menu, client_for, django_capture_on_commit_callbacks
) -> None:
    tight_grill(tenant_a)
    base = f"/api/v1/locations/{tenant_a.location.id}/kitchen"
    with freeze_time(START):
        check = starter_then_main(tenant_a, menu, django_capture_on_commit_callbacks)
        cook = client_for(tenant_a.user("cook"))
        load = cook.get(base + "/load")
        pacing = cook.get(base + "/pacing", {"check_id": str(check.id)})
        times = cook.get(base + "/cook-times")
        other = cook.get(base + "/pacing", {"check_id": str(uuid.uuid4())})
        bad = cook.get(base + "/pacing", {"check_id": "nope"})
    assert load.status_code == 200, load.content
    grill = next(s for s in load.json()["stations"] if s["name"] == "Grill")
    assert grill["open_tickets"] == 0  # the burger is held
    fry = next(s for s in load.json()["stations"] if s["name"] == "Fry")
    assert fry["open_tickets"] == 1 and fry["estimated_minutes"] == 8
    assert fry["late_tickets"] == []
    assert pacing.status_code == 200
    [row] = pacing.json()["suggestions"]
    assert row["course"] == "main" and row["due"] is False
    assert other.json()["suggestions"] == []
    assert bad.status_code == 400
    assert times.status_code == 200
    assert times.json()["min_samples"] == nexus.MIN_SAMPLES
    assert times.json()["items"] == []


def test_kds07_api_late_tickets_inline_for_cooks(
    tenant_a, menu, client_for, django_capture_on_commit_callbacks
) -> None:
    tight_grill(tenant_a)
    with freeze_time(START):
        open_and_send(tenant_a, django_capture_on_commit_callbacks, burger(menu))
        body = client_for(tenant_a.user("cook")).get(
            f"/api/v1/locations/{tenant_a.location.id}/kitchen/load"
        )
    grill = next(s for s in body.json()["stations"] if s["name"] == "Grill")
    [late] = grill["late_tickets"]
    assert late["minutes_over"] == 4 and late["table_label"] == "12"


@pytest.mark.parametrize("path", ["load", "pacing", "cook-times"])
def test_kds07_api_permissions_and_tenant_isolation(
    path, tenant_a, tenant_b, client_for
) -> None:
    url = f"/api/v1/locations/{tenant_a.location.id}/kitchen/{path}"
    assert client_for(tenant_a.user("host")).get(url).status_code == 403
    assert client_for(tenant_a.user("cashier")).get(url).status_code == 403
    assert client_for(tenant_a.user("chef")).get(url).status_code == 200
    assert client_for(tenant_b.user("owner")).get(url).status_code == 404
