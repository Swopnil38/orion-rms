"""AI-HOST v1: predicted turns, table suggestion, waitlist ETA and no-show risk."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from django.utils import timezone
from freezegun import freeze_time

from apps.accounts import permissions as perms
from apps.floor import services as floor
from apps.floor.tests.factories import make_floor
from apps.intelligence import selectors
from apps.intelligence.host import rules as host
from apps.intelligence.models import RecommendationStatus

pytestmark = pytest.mark.django_db

NOW = datetime(2026, 10, 5, 19, 0, tzinfo=UTC)  # a Monday, dinner
FLOOR = {perms.FLOOR_MANAGE_RESERVATIONS}


@pytest.fixture(autouse=True)
def utc_location(tenant_a: Any) -> None:
    tenant_a.location.timezone = "UTC"
    tenant_a.location.save()


def seat_and_leave(tenant: Any, table: Any, covers: int, start: datetime, minutes: int) -> None:
    with freeze_time(start) as frozen:
        s = floor.seat(location=tenant.location, table_ids=[table.id], covers=covers)
        frozen.tick(timedelta(minutes=minutes))
        floor.close_seating(seating_id=s.id, location=tenant.location)


def book(tenant: Any, starts_at: datetime, party: int, phone: str, **extra: Any) -> Any:
    return floor.create_reservation(
        location=tenant.location,
        data={
            "guest_name": "Pat Lee",
            "guest_phone": phone,
            "party_size": party,
            "starts_at": starts_at,
            **extra,
        },
    )


# --- Predicted turn ----------------------------------------------------------------------------


def test_host_turn_falls_back_to_reservation_defaults_without_history(tenant_a) -> None:
    floor.update_settings(location=tenant_a.location, data={"durations": {"2": 90}})
    model = host.turn_model(tenant_a.location, NOW)
    two = model.predict(2, NOW)
    assert (two.minutes, two.basis, two.samples) == (90, "default", 0)
    assert model.predict(5, NOW).minutes == 120  # the location's default duration
    assert "not enough history" in two.describe()


def test_host_turn_is_the_median_by_party_size_and_daypart(tenant_a) -> None:
    _, t = make_floor(tenant_a)
    for day, minutes in enumerate((60, 70, 80, 90, 100), start=1):
        seat_and_leave(tenant_a, t["1"], 2, NOW - timedelta(days=day), minutes)
    seat_and_leave(tenant_a, t["1"], 2, NOW - timedelta(days=90), 300)  # outside the window
    model = host.turn_model(tenant_a.location, NOW)
    dinner = model.predict(2, NOW)
    assert (dinner.minutes, dinner.samples, dinner.basis) == (80, 5, "party_daypart")
    lunch = model.predict(1, NOW.replace(hour=12))
    assert (lunch.minutes, lunch.basis) == (80, "party")  # no lunch history: whole-day median
    assert model.predict(4, NOW).basis == "default"  # different party size bucket
    rows = {(r.party, r.daypart): r for r in host.turn_table(tenant_a.location, NOW)}
    assert rows[("1-2", "dinner")].minutes == 80 and rows[("3-4", "dinner")].basis == "default"


# --- Table suggestion --------------------------------------------------------------------------


def sectioned_floor(tenant: Any) -> dict[str, Any]:
    plan = floor.save_floor_plan(location=tenant.location, name="Main")
    window = floor.save_section(location=tenant.location, name="Window")
    bar = floor.save_section(location=tenant.location, name="Bar side")
    rows = [
        ("1", 2, 4, window),
        ("2", 2, 4, bar),
        ("3", 2, 4, bar),
        ("4", 4, 6, window),
        ("5", 1, 2, window),
        ("6", 2, 4, window),
    ]
    tables = floor.save_layout(
        plan=plan,
        tables=[
            {"name": n, "seats_min": lo, "seats_max": hi, "section_id": s.id}
            for n, lo, hi, s in rows
        ],
    )
    return {t.name: t for t in tables}


def test_host_suggests_tables_by_fit_section_balance_and_bookings(tenant_a) -> None:
    t = sectioned_floor(tenant_a)
    with freeze_time(NOW):
        floor.seat(location=tenant_a.location, table_ids=[t["3"].id], covers=4)  # bar side busy
        book(tenant_a, NOW + timedelta(minutes=30), 4, "5550001000", table_ids=[t["1"].id])
        result = host.suggest_tables(tenant_a.location, 4, timezone.now())
    names = [s.name for s in result.tables]
    # 1 is held in 30 min, 3 is seated, 5 is too small; 6 beats 2 on section balance; 4 has
    # two spare seats.
    assert names == ["6", "2", "4"]
    six, two, four = result.tables
    assert six.score == 100 and two.score == 100 - 2 * 4 and four.score == 100 - 15 * 2
    assert "a perfect fit" in six.reasons[0]
    assert "Bar side has 4 covers seated (lightest: 0)" in two.reasons[1]
    assert "2 spare seats" in four.reasons[0]
    assert result.turn.basis == "default" and result.message == ""


def test_host_suggestion_with_no_table_that_fits(tenant_a) -> None:
    sectioned_floor(tenant_a)
    result = host.suggest_tables(tenant_a.location, 9, NOW)
    assert result.tables == [] and result.message == "No table seats a party of 9."


def test_host_suggestion_when_every_fitting_table_is_taken(tenant_a) -> None:
    t = sectioned_floor(tenant_a)
    with freeze_time(NOW):
        floor.seat(location=tenant_a.location, table_ids=[t["4"].id], covers=6)
        result = host.suggest_tables(tenant_a.location, 6, timezone.now())
    assert result.tables == [] and "seated or held" in result.message


def test_host_suggest_table_api(tenant_a, tenant_b, client_for) -> None:
    sectioned_floor(tenant_a)
    url = f"/api/v1/locations/{tenant_a.location.id}/floor/suggest-table"
    hostess = client_for(tenant_a.user("host"))
    body = hostess.get(url, {"party_size": 2})
    assert body.status_code == 200, body.content
    data = body.json()
    assert data["party_size"] == 2 and data["predicted_turn"]["basis"] == "default"
    assert data["tables"][0]["name"] == "5" and data["tables"][0]["reasons"]
    assert hostess.get(url).status_code == 400  # party_size is required
    assert hostess.get(url, {"party_size": 0}).status_code == 400
    assert client_for(tenant_a.user("cook")).get(url, {"party_size": 2}).status_code == 403
    assert client_for(tenant_b.user("owner")).get(url, {"party_size": 2}).status_code == 404
    turns = hostess.get(f"/api/v1/locations/{tenant_a.location.id}/floor/turn-times")
    assert turns.status_code == 200 and len(turns.json()) == 12
    assert (
        client_for(tenant_a.user("cook"))
        .get(f"/api/v1/locations/{tenant_a.location.id}/floor/turn-times")
        .status_code
        == 403
    )


# --- Waitlist ETA ------------------------------------------------------------------------------


def two_tables(tenant: Any) -> dict[str, Any]:
    _, t = make_floor(tenant, n=2)
    return t


def test_host_waitlist_eta_from_predicted_turns(tenant_a) -> None:
    t = two_tables(tenant_a)
    loc = tenant_a.location
    with freeze_time(NOW - timedelta(minutes=30)):
        for name in ("1", "2"):
            floor.seat(location=loc, table_ids=[t[name].id], covers=2)
    with freeze_time(NOW - timedelta(minutes=10)) as frozen:
        for name, size in (("A", 2), ("B", 2), ("C", 3), ("D", 9)):
            floor.add_to_waitlist(location=loc, name=name, party_size=size, quoted_minutes=20)
            frozen.tick(timedelta(seconds=10))
    rows = host.waitlist_eta(loc, NOW)
    # Both tables were seated 30 min ago and parties of 2 stay 120 min (default).
    assert [r.eta_minutes for r in rows] == [90, 90, 210, None]
    assert [r.position for r in rows] == [1, 2, 3, 4]
    assert rows[0].table_name != rows[1].table_name
    assert rows[0].waited_minutes == 10 and rows[0].quoted_minutes == 20
    assert "usually stays 120 min" in rows[0].explanation
    assert rows[3].explanation == "No table seats a party of 9."


def test_host_waitlist_eta_respects_upcoming_reservations(tenant_a) -> None:
    t = make_floor(tenant_a, n=1)[1]
    loc = tenant_a.location
    with freeze_time(NOW):
        book(tenant_a, NOW + timedelta(minutes=30), 2, "5550002000", table_ids=[t["1"].id])
        floor.add_to_waitlist(location=loc, name="Walk-in", party_size=2, quoted_minutes=15)
        [row] = host.waitlist_eta(loc, timezone.now())
    # Free now, but a 120-minute booking starts in 30 min: the walk-in waits until it ends.
    assert row.eta_minutes == 150
    assert "held for a booking" in row.explanation


def test_host_waitlist_eta_is_zero_for_a_free_table(tenant_a) -> None:
    two_tables(tenant_a)
    with freeze_time(NOW):
        floor.add_to_waitlist(location=tenant_a.location, name="X", party_size=2, quoted_minutes=5)
        [row] = host.waitlist_eta(tenant_a.location, timezone.now())
    assert row.eta_minutes == 0 and row.explanation.endswith("free now.")


def test_host_waitlist_eta_api_keeps_waitlist_intact(tenant_a, tenant_b, client_for) -> None:
    two_tables(tenant_a)
    base = f"/api/v1/locations/{tenant_a.location.id}/waitlist"
    with freeze_time(NOW):
        floor.add_to_waitlist(location=tenant_a.location, name="X", party_size=2, quoted_minutes=5)
        hostess = client_for(tenant_a.user("host"))
        eta = hostess.get(base + "/eta")
        listing = hostess.get(base)
        denied = client_for(tenant_a.user("cook")).get(base + "/eta")
        other = client_for(tenant_b.user("owner")).get(base + "/eta")
    assert eta.status_code == 200 and eta.json()[0]["eta_minutes"] == 0
    assert listing.status_code == 200 and listing.json()[0]["name"] == "X"
    assert denied.status_code == 403 and other.status_code == 404


# --- No-show risk ------------------------------------------------------------------------------


def two_past_no_shows(tenant: Any, phone: str) -> None:
    for days in (40, 20):
        when = NOW - timedelta(days=days)
        with freeze_time(when):
            r = book(tenant, when + timedelta(hours=1), 2, phone)
        with freeze_time(when + timedelta(hours=2)):
            floor.mark_no_show(reservation=r)


def test_host_no_show_score_from_history_and_lead_time(tenant_a) -> None:
    two_past_no_shows(tenant_a, "5550003000")
    with freeze_time(NOW):
        risky = book(tenant_a, NOW + timedelta(days=20), 8, "5550003000")
        fresh = book(tenant_a, NOW + timedelta(hours=2), 2, "5550004000")
        confirmed = book(tenant_a, NOW + timedelta(hours=2, minutes=30), 2, "5550005000")
        floor.confirm(reservation=confirmed)
        confirmed.refresh_from_db()
        far = book(tenant_a, NOW + timedelta(days=5), 2, "5550006000")
    scores = {
        r.reservation_id: r
        for r in host.no_show_risk(tenant_a.location, [risky, fresh, confirmed, far])
    }
    r = scores[risky.id]
    factors = {f.factor: f.points for f in r.reasons}
    # base 10 + 2 no-shows (50) + booked 20 days ahead (15) + party of 8 (5)
    assert factors == {"past_no_show": 50, "lead_over_14_days": 15, "large_party": 5}
    assert (r.score, r.level) == (80, "high")
    # base 10 + first booking (10) + booked within 3 hours (-5)
    assert (scores[fresh.id].score, scores[fresh.id].level) == (15, "low")
    assert scores[confirmed.id].score == 0  # clamped at 0 after the confirmed bonus
    # base 10 + first booking (10) + 3–14 days ahead (5)
    assert (scores[far.id].score, scores[far.id].level) == (25, "low")


def test_host_no_show_score_with_no_reservations(tenant_a) -> None:
    assert host.no_show_risk(tenant_a.location, []) == []


def test_host_high_risk_large_party_today_raises_one_info_alert(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    two_past_no_shows(tenant_a, "5550007000")
    with freeze_time(NOW), django_capture_on_commit_callbacks(execute=True):
        big = book(tenant_a, NOW + timedelta(hours=4), 8, "5550007000")
        book(tenant_a, NOW + timedelta(hours=4, minutes=15), 2, "5550007000")  # small party
    with freeze_time(NOW):  # the feed hides recommendations that have expired by the real clock
        recs = list(selectors.feed(tenant_a.location, FLOOR))
    assert len(recs) == 1
    rec = recs[0]
    assert rec.kind == "host.no_show_risk" and rec.severity == "info" and rec.domain == "host"
    assert rec.evidence["reservation_id"] == str(big.id) and rec.evidence["score"] == 65
    assert "65/100" in rec.title and "2 past no-shows (+50)" in rec.explanation
    with freeze_time(NOW):
        assert host.generate(tenant_a.location, timezone.now()) == 1  # refreshed, not duplicated
    assert selectors.recommendations(tenant_a.location).count() == 1
    with freeze_time(NOW), django_capture_on_commit_callbacks(execute=True):
        floor.cancel_reservation(reservation=big, notify=False)
    rec.refresh_from_db()
    assert rec.status == RecommendationStatus.EXPIRED


def test_host_no_alert_for_bookings_on_other_days(tenant_a, django_capture_on_commit_callbacks):  # type: ignore[no-untyped-def]
    two_past_no_shows(tenant_a, "5550008000")
    with freeze_time(NOW), django_capture_on_commit_callbacks(execute=True):
        book(tenant_a, NOW + timedelta(days=3), 8, "5550008000")
        assert host.generate(tenant_a.location, timezone.now()) == 0
    assert not selectors.recommendations(tenant_a.location).exists()


@freeze_time(NOW)  # sessions must be created inside the frozen clock too
def test_host_no_show_risk_api(tenant_a, tenant_b, client_for) -> None:
    with freeze_time(NOW):
        r = book(tenant_a, NOW + timedelta(hours=2), 2, "5550009000")
        url = f"/api/v1/locations/{tenant_a.location.id}/reservations/no-show-risk"
        ok = client_for(tenant_a.user("host")).get(url, {"day": "2026-10-05"})
        today = client_for(tenant_a.user("host")).get(url)
        bad = client_for(tenant_a.user("host")).get(url, {"day": "05/10"})
        denied = client_for(tenant_a.user("server")).get(url)
        other = client_for(tenant_b.user("owner")).get(url)
    assert ok.status_code == 200, ok.content
    [row] = ok.json()
    assert row["reservation_id"] == str(r.id) and row["score"] == 15 and row["level"] == "low"
    assert {f["factor"] for f in row["reasons"]} == {"first_time", "lead_under_3_hours"}
    assert today.json() == ok.json()
    assert bad.status_code == 400 and denied.status_code == 403 and other.status_code == 404
