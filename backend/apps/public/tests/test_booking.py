"""FOH-05 online booking widget: availability, booking, manage links, deposits."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone
from freezegun import freeze_time

from apps.floor import selectors as floor_selectors
from apps.floor import services as floor
from apps.floor.models import Reservation, ReservationStatus
from apps.floor.tests.factories import make_floor
from apps.integrations import registry
from apps.public import services, tasks, tokens
from apps.public.models import DepositHold, DepositStatus

from .factories import booking_body, booking_token_for, public_setup, start_at

pytestmark = pytest.mark.django_db

SLUG = "alpha-eats"


@pytest.fixture(autouse=True)
def _clean_outboxes():
    registry.fake_sms().outbox.clear()
    mail.outbox.clear()


@pytest.fixture
def venue(tenant_a):
    make_floor(tenant_a)
    return public_setup(tenant_a, SLUG)


def key() -> dict[str, str]:
    return {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}


def book(api, tenant, **extra):
    return api.post(
        f"/api/v1/public/locations/{SLUG}/bookings",
        booking_body(tenant, **extra),
        format="json",
        **key(),
    )


def manage(token: str, action: str = "") -> str:
    return f"/api/v1/public/bookings/{token}" + (f"/{action}" if action else "")


class TestAvailability:
    def test_foh05_location_page_is_keyed_by_slug_and_shows_policy(self, api, venue) -> None:
        r = api.get(f"/api/v1/public/locations/{SLUG}")
        assert r.status_code == 200
        body = r.json()
        assert body["slug"] == SLUG
        assert body["booking"]["cancellation_policy"].startswith("Free cancellation")
        assert body["booking"]["deposit"]["per_cover"] == {"amount": 0, "currency": "USD"}
        assert api.get("/api/v1/public/locations/no-such-place").status_code == 404

    def test_foh05_booking_off_is_not_found(self, api, tenant_a, venue) -> None:
        services.update_settings(
            location=tenant_a.location, data={"booking_enabled": False}, actor=tenant_a.user("gm")
        )
        assert api.get(f"/api/v1/public/locations/{SLUG}").status_code == 200
        day = start_at(tenant_a).date().isoformat()
        r = api.get(f"/api/v1/public/locations/{SLUG}/availability?date={day}&party_size=2")
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "booking_disabled"
        assert book(api, tenant_a).status_code == 404

    def test_foh05_availability_lists_slots_and_honours_capacity_rule(
        self, api, tenant_a, venue
    ) -> None:
        floor.update_settings(location=tenant_a.location, data={"max_covers_per_slot": 4})
        day = start_at(tenant_a).date().isoformat()
        url = f"/api/v1/public/locations/{SLUG}/availability?date={day}&party_size=2"
        slots = {s["starts_at"]: s["available"] for s in api.get(url).json()["slots"]}
        assert len(slots) == 10  # 17:00 .. 21:30 every 30 minutes
        assert all(slots.values())
        assert book(api, tenant_a, party_size=4).status_code == 201  # fills the 15-min slot
        after = {s["starts_at"]: s["available"] for s in api.get(url).json()["slots"]}
        full = start_at(tenant_a).isoformat().replace("+00:00", "Z")
        assert sum(1 for v in after.values() if not v) == 1, full
        r = book(api, tenant_a, party_size=2)
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "slot_unavailable"

    def test_foh05_availability_validates_input(self, api, tenant_a, venue) -> None:
        base = f"/api/v1/public/locations/{SLUG}/availability"
        assert api.get(base + "?date=nope&party_size=2").status_code == 400
        day = start_at(tenant_a).date().isoformat()
        assert api.get(f"{base}?date={day}&party_size=0").status_code == 400
        assert api.get(f"{base}?date={day}&party_size=99").status_code == 400

    def test_foh05_slots_outside_notice_and_horizon_are_unavailable(
        self, api, tenant_a, venue
    ) -> None:
        far = start_at(tenant_a, days=90).date().isoformat()
        r = api.get(f"/api/v1/public/locations/{SLUG}/availability?date={far}&party_size=2")
        assert r.status_code == 200
        assert not any(s["available"] for s in r.json()["slots"])

    def test_foh05_closed_weekday_has_no_slots(self, api, tenant_a, venue) -> None:
        day = start_at(tenant_a)
        services.update_settings(
            location=tenant_a.location,
            data={"booking_closed_weekdays": [day.weekday()]},
            actor=tenant_a.user("gm"),
        )
        r = api.get(f"/api/v1/public/locations/{SLUG}/availability?date={day.date()}&party_size=2")
        assert r.json()["slots"] == []
        assert book(api, tenant_a).status_code == 422


class TestBooking:
    def test_foh05_booking_holds_a_table_and_confirms_by_sms_and_email(
        self, api, tenant_a, venue, django_capture_on_commit_callbacks
    ) -> None:
        with django_capture_on_commit_callbacks(execute=True):
            r = book(api, tenant_a, notes="Window please", occasion="birthday")
        assert r.status_code == 201, r.content
        body = r.json()
        assert body["booking"]["status"] == "booked"
        assert body["booking"]["party_size"] == 2
        assert body["booking"]["can_change"] is True
        assert body["booking"]["deposit"] is None
        reservation = Reservation.objects.get()
        assert reservation.source == "online"
        assert reservation.holds.filter(active=True).count() == 1
        assert reservation.confirmation_sent_at is not None
        sms = registry.fake_sms().outbox[-1]
        assert sms.to == "+15557770001" and "/book/manage/" in sms.body
        assert "Free cancellation" in sms.body
        assert mail.outbox[-1].to == ["dana@example.test"]
        assert body["manage_token"] in mail.outbox[-1].body

    def test_foh05_response_never_contains_guest_pii(self, api, tenant_a, venue) -> None:
        r = book(api, tenant_a)
        text = r.content.decode()
        for secret in ("Dana", "5557770001", "dana@example.test"):
            assert secret not in text

    def test_foh05_requires_name_and_a_contact(self, api, tenant_a, venue) -> None:
        r = api.post(
            f"/api/v1/public/locations/{SLUG}/bookings",
            booking_body(tenant_a, phone="", email=""),
            format="json",
            **key(),
        )
        assert r.status_code == 400
        assert "phone" in r.json()["error"]["fields"]

    def test_foh05_never_double_books_a_table(self, api, tenant_a, venue) -> None:
        """Six tables, so the seventh booking for one time must be refused."""
        for i in range(6):
            assert (
                book(api, tenant_a, name=f"Guest {i}", phone=f"+1555777010{i}").status_code == 201
            )
        r = book(api, tenant_a, name="One too many", phone="+15557779999")
        assert r.status_code == 422 and r.json()["error"]["code"] == "slot_unavailable"
        holds = [
            h.table_id for res in Reservation.objects.all() for h in res.holds.filter(active=True)
        ]
        assert len(holds) == len(set(holds)) == 6

    def test_foh05_oversized_party_is_told_to_call(self, api, tenant_a, venue) -> None:
        r = book(api, tenant_a, party_size=9)
        assert r.status_code == 422 and r.json()["error"]["code"] == "party_too_large"

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"hour": 16},  # before the first slot
            {"hour": 22},  # after the last slot
            {"hour": 19, "minute": 10},  # off the slot grid
            {"days": 0, "hour": 17},  # inside the minimum notice (frozen below)
            {"days": 61},  # beyond the booking horizon
        ],
    )
    def test_foh05_times_outside_the_rules_are_refused(self, api, tenant_a, venue, kwargs) -> None:
        with freeze_time("2026-10-05 16:30:00+00:00"):
            when = start_at(tenant_a, **{"days": 1, **kwargs})
            if kwargs.get("days") == 0:
                when = timezone.now() + timedelta(minutes=20)
            r = api.post(
                f"/api/v1/public/locations/{SLUG}/bookings",
                booking_body(tenant_a, starts_at=when.isoformat()),
                format="json",
                **key(),
            )
        assert r.status_code == 422, r.content
        assert r.json()["error"]["code"] == "slot_unavailable"

    def test_foh05_replayed_request_creates_one_booking(self, api, tenant_a, venue) -> None:
        headers = key()
        body = booking_body(tenant_a)
        first = api.post(
            f"/api/v1/public/locations/{SLUG}/bookings", body, format="json", **headers
        )
        second = api.post(
            f"/api/v1/public/locations/{SLUG}/bookings", body, format="json", **headers
        )
        assert first.status_code == second.status_code == 201
        assert first.json() == second.json()
        assert Reservation.objects.count() == 1

    def test_foh05_booking_needs_an_idempotency_key(self, api, tenant_a, venue) -> None:
        r = api.post(
            f"/api/v1/public/locations/{SLUG}/bookings", booking_body(tenant_a), format="json"
        )
        assert r.status_code == 400
        assert r.json()["error"]["code"] == "idempotency_key_required"

    def test_foh05_captcha_hook_blocks_bots_when_enabled(self, api, tenant_a, venue) -> None:
        services.update_settings(
            location=tenant_a.location, data={"require_captcha": True}, actor=tenant_a.user("gm")
        )
        assert book(api, tenant_a).status_code == 403
        denied = book(api, tenant_a, captcha_token="fail")
        assert denied.status_code == 403 and denied.json()["error"]["code"] == "captcha_failed"
        assert Reservation.objects.count() == 0
        assert book(api, tenant_a, captcha_token="human").status_code == 201

    def test_foh05_online_booking_follows_existing_reservation_rules_in_floor_view(
        self, api, tenant_a, venue
    ) -> None:
        """A staff view of the same day sees the online booking and its table hold."""
        assert book(api, tenant_a).status_code == 201
        day = start_at(tenant_a).date()
        rows = list(floor_selectors.reservations_for_day(tenant_a.location, day))
        assert len(rows) == 1 and rows[0].source == "online"
        free = floor_selectors.available_tables(tenant_a.location, rows[0].starts_at, 105, 2)
        assert len(free) == 5


class TestManageLink:
    def make(self, api, tenant_a):
        r = book(api, tenant_a)
        assert r.status_code == 201
        return r.json()["manage_token"], r.json()["booking"]["id"]

    def test_foh05_view_booking_by_token_only(self, api, tenant_a, venue) -> None:
        token, booking_id = self.make(api, tenant_a)
        r = api.get(manage(token))
        assert r.status_code == 200 and r.json()["id"] == booking_id
        assert api.get(manage(token[:-2] + "xx")).status_code == 404

    def test_foh05_cancel_by_token_is_idempotent_and_frees_the_table(
        self, api, tenant_a, venue, django_capture_on_commit_callbacks
    ) -> None:
        token, _ = self.make(api, tenant_a)
        registry.fake_sms().outbox.clear()
        with django_capture_on_commit_callbacks(execute=True):
            r = api.post(manage(token, "cancel"), {}, format="json")
        assert r.status_code == 200 and r.json()["status"] == "canceled"
        assert "canceled" in registry.fake_sms().outbox[-1].body
        again = api.post(manage(token, "cancel"), {}, format="json")
        assert again.status_code == 200 and again.json()["status"] == "canceled"
        assert Reservation.objects.get().holds.filter(active=True).count() == 0
        # The time is bookable again.
        assert book(api, tenant_a, name="Next Guest").status_code == 201

    def test_foh05_cannot_cancel_after_arrival(self, api, tenant_a, venue) -> None:
        token, booking_id = self.make(api, tenant_a)
        floor.mark_arrived(reservation=Reservation.objects.get(pk=booking_id))
        r = api.post(manage(token, "cancel"), {}, format="json")
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "booking_not_cancelable"

    def test_foh05_change_time_and_party_size(self, api, tenant_a, venue) -> None:
        token, booking_id = self.make(api, tenant_a)
        new_time = start_at(tenant_a, days=3, hour=20)
        r = api.post(
            manage(token, "change"),
            {"starts_at": new_time.isoformat(), "party_size": 4},
            format="json",
        )
        assert r.status_code == 200, r.content
        assert r.json()["booking"]["party_size"] == 4
        assert r.json()["manage_token"]
        res = Reservation.objects.get(pk=booking_id)
        assert res.starts_at == new_time and res.party_size == 4
        assert res.holds.filter(active=True).count() == 1

    def test_foh05_change_inside_cutoff_is_refused(self, api, tenant_a, venue) -> None:
        token, _ = self.make(api, tenant_a)
        with freeze_time(timezone.now() + timedelta(days=1, hours=23)):
            r = api.post(
                manage(token, "change"),
                {"starts_at": start_at(tenant_a, days=4).isoformat()},
                format="json",
            )
        assert r.status_code == 422 and r.json()["error"]["code"] == "too_late_to_change"

    def test_foh05_change_to_a_full_time_is_refused(self, api, tenant_a, venue) -> None:
        floor.update_settings(location=tenant_a.location, data={"max_covers_per_slot": 2})
        target = start_at(tenant_a, days=3, hour=20)
        assert book(api, tenant_a, starts_at=target.isoformat(), name="Other").status_code == 201
        token, _ = self.make(api, tenant_a)
        r = api.post(manage(token, "change"), {"starts_at": target.isoformat()}, format="json")
        assert r.status_code == 422 and r.json()["error"]["code"] == "slot_unavailable"

    def test_foh05_staff_made_bookings_have_no_public_page(
        self, api, tenant_a, venue, client_for
    ) -> None:
        guest_booking = floor.create_reservation(
            location=tenant_a.location,
            data={
                "party_size": 2,
                "starts_at": start_at(tenant_a),
                "guest_name": "Phone Guest",
                "guest_phone": "+15558880000",
                "source": "phone",
            },
        )
        token = booking_token_for(tenant_a.location.id, guest_booking.id)
        assert api.get(manage(token)).status_code == 404


class TestDeposit:
    @pytest.fixture
    def deposit_venue(self, tenant_a):
        make_floor(tenant_a)
        return public_setup(
            tenant_a,
            SLUG,
            deposit_per_cover=2000,
            booking_max_days_ahead=7,
            deposit_min_party_size=2,
        )

    def start(self, api, tenant_a, **extra):
        r = book(api, tenant_a, **extra)
        assert r.status_code == 201, r.content
        return r.json()

    def gateway(self):
        return registry.fake_gateway()

    def test_foh05_deposit_booking_waits_for_card_before_confirming(
        self, api, tenant_a, deposit_venue, django_capture_on_commit_callbacks
    ) -> None:
        with django_capture_on_commit_callbacks(execute=True):
            body = self.start(api, tenant_a, party_size=3)
        assert body["booking"]["status"] == "pending_deposit"
        deposit = body["booking"]["deposit"]
        assert deposit["amount"] == {"amount": 6000, "currency": "USD"}
        assert deposit["client_secret"].endswith("_secret_fake")
        assert deposit["publishable_key"]
        assert registry.fake_sms().outbox == []  # nothing is confirmed yet
        token = body["manage_token"]
        r = api.post(manage(token, "deposit/confirm"), {}, format="json")
        assert r.status_code == 409 and r.json()["error"]["code"] == "deposit_incomplete"
        hold = DepositHold.objects.get()
        self.gateway().complete_in_browser(hold.provider_intent_id)
        with django_capture_on_commit_callbacks(execute=True):
            r = api.post(manage(token, "deposit/confirm"), {}, format="json")
        assert r.status_code == 200, r.content
        assert r.json()["status"] == "booked"
        assert r.json()["deposit"]["status"] == "held"
        hold.refresh_from_db()
        assert hold.status == DepositStatus.HELD and hold.card_last4 == "4242"
        assert "card hold of $60.00" in registry.fake_sms().outbox[-1].body
        # Repeating confirm changes nothing.
        assert api.post(manage(token, "deposit/confirm"), {}, format="json").status_code == 200
        assert len(registry.fake_sms().outbox) == 1

    def test_foh05_deposit_only_where_the_rules_say(self, api, tenant_a, deposit_venue) -> None:
        body = self.start(api, tenant_a, party_size=1)  # below deposit_min_party_size
        assert body["booking"]["deposit"] is None
        assert DepositHold.objects.count() == 0

    def test_foh05_deposit_on_configured_dates_only(self, api, tenant_a, deposit_venue) -> None:
        other = start_at(tenant_a, days=3).date()
        services.update_settings(
            location=tenant_a.location,
            data={"deposit_dates": [other]},
            actor=tenant_a.user("gm"),
        )
        assert self.start(api, tenant_a)["booking"]["deposit"] is None
        special = self.start(
            api, tenant_a, starts_at=start_at(tenant_a, days=3).isoformat(), name="Fri Guest"
        )
        assert special["booking"]["deposit"]["amount"]["amount"] == 4000

    def test_foh05_timely_cancel_releases_the_hold(self, api, tenant_a, deposit_venue) -> None:
        body = self.start(api, tenant_a)
        hold = DepositHold.objects.get()
        self.gateway().complete_in_browser(hold.provider_intent_id)
        token = body["manage_token"]
        api.post(manage(token, "deposit/confirm"), {}, format="json")
        r = api.post(manage(token, "cancel"), {}, format="json")
        assert r.status_code == 200 and r.json()["deposit"]["status"] == "released"
        assert self.gateway().intents[hold.provider_intent_id]["status"] == "canceled"

    def test_foh05_late_cancel_keeps_the_deposit(self, api, tenant_a, deposit_venue) -> None:
        when = start_at(tenant_a, days=1)
        body = self.start(api, tenant_a, starts_at=when.isoformat())
        hold = DepositHold.objects.get()
        self.gateway().complete_in_browser(hold.provider_intent_id)
        token = body["manage_token"]
        api.post(manage(token, "deposit/confirm"), {}, format="json")
        with freeze_time(when - timedelta(hours=10)):  # inside the 24h window
            r = api.post(manage(token, "cancel"), {}, format="json")
        assert r.status_code == 200 and r.json()["deposit"]["status"] == "captured"
        assert self.gateway().intents[hold.provider_intent_id]["captured"] == 4000

    def test_foh05_no_show_captures_and_arrival_releases(
        self, api, tenant_a, deposit_venue, django_capture_on_commit_callbacks
    ) -> None:
        first = self.start(api, tenant_a, name="Later No Show")
        second = self.start(api, tenant_a, name="Shows Up", phone="+15557770002")
        for body in (first, second):
            r = api.post(manage(body["manage_token"], "deposit"), {}, format="json")
            assert r.status_code == 200
        for hold in DepositHold.objects.all():
            self.gateway().complete_in_browser(hold.provider_intent_id)
        for body in (first, second):
            api.post(manage(body["manage_token"], "deposit/confirm"), {}, format="json")
        noshow = Reservation.objects.get(pk=first["booking"]["id"])
        arrives = Reservation.objects.get(pk=second["booking"]["id"])
        with django_capture_on_commit_callbacks(execute=True):
            floor.mark_arrived(reservation=arrives)
        with (
            freeze_time(noshow.starts_at + timedelta(minutes=30)),
            django_capture_on_commit_callbacks(execute=True),
        ):
            floor.mark_no_show(reservation=noshow)
        assert DepositHold.objects.get(reservation=noshow).status == DepositStatus.CAPTURED
        assert DepositHold.objects.get(reservation=arrives).status == DepositStatus.RELEASED

    def test_foh05_unpaid_deposit_expires_and_releases_the_table(
        self, api, tenant_a, deposit_venue
    ) -> None:
        body = self.start(api, tenant_a)
        hold = DepositHold.objects.get()
        assert tasks.expire_unconfirmed_deposits() == 0  # still within the window
        with freeze_time(timezone.now() + timedelta(minutes=services.DEPOSIT_PENDING_MINUTES + 1)):
            assert tasks.expire_unconfirmed_deposits() == 1
            assert tasks.expire_unconfirmed_deposits() == 0  # nothing left to do
        hold.refresh_from_db()
        assert hold.status == DepositStatus.EXPIRED
        res = Reservation.objects.get()
        assert res.status == ReservationStatus.CANCELED
        assert res.holds.filter(active=True).count() == 0
        r = api.post(manage(body["manage_token"], "deposit/confirm"), {}, format="json")
        assert r.status_code == 409 and r.json()["error"]["code"] == "deposit_expired"

    def test_foh05_authorized_but_unconfirmed_card_is_secured_not_dropped(
        self, api, tenant_a, deposit_venue
    ) -> None:
        self.start(api, tenant_a)
        hold = DepositHold.objects.get()
        self.gateway().complete_in_browser(hold.provider_intent_id)  # guest closed the tab
        with freeze_time(timezone.now() + timedelta(minutes=30)):
            assert tasks.expire_unconfirmed_deposits() == 0
        hold.refresh_from_db()
        assert hold.status == DepositStatus.HELD

    def test_foh05_declined_card_is_reported_and_retryable(
        self, api, tenant_a, deposit_venue
    ) -> None:
        body = self.start(api, tenant_a)
        hold = DepositHold.objects.get()
        self.gateway().complete_in_browser(hold.provider_intent_id, approve=False)
        r = api.post(manage(body["manage_token"], "deposit/confirm"), {}, format="json")
        assert r.status_code == 422 and r.json()["error"]["code"] == "deposit_declined"
        self.gateway().complete_in_browser(hold.provider_intent_id)
        assert (
            api.post(manage(body["manage_token"], "deposit/confirm"), {}, format="json").status_code
            == 200
        )

    def test_foh05_change_that_alters_the_deposit_is_refused(
        self, api, tenant_a, deposit_venue
    ) -> None:
        body = self.start(api, tenant_a)
        r = api.post(manage(body["manage_token"], "change"), {"party_size": 4}, format="json")
        assert r.status_code == 422 and r.json()["error"]["code"] == "deposit_would_change"

    def test_foh05_deposit_settings_cannot_outlive_a_card_hold(self, tenant_a) -> None:
        make_floor(tenant_a)
        from apps.core import errors

        with pytest.raises(errors.ValidationError):
            public_setup(tenant_a, SLUG, deposit_per_cover=1000, booking_max_days_ahead=30)


class TestTokens:
    def test_foh05_tampered_wrong_purpose_and_expired_tokens_fail_closed(
        self, api, tenant_a, venue
    ) -> None:
        token = book(api, tenant_a).json()["manage_token"]
        flipped = token[:-1] + ("A" if token[-1] != "A" else "B")
        assert api.get(manage(flipped)).status_code == 404
        assert api.get(manage("not-a-token")).status_code == 404
        assert api.get(manage("x" * 2000)).status_code == 404
        # A table QR token is not a booking token, and vice versa.
        from .factories import table_token

        _, tables = make_floor_tables(tenant_a)
        assert api.get(manage(table_token(tenant_a, tables["1"]))).status_code == 404
        # Signed but expired.
        with freeze_time(timezone.now() + timedelta(days=30)):
            r = api.get(manage(token))
        assert r.status_code == 404 and r.json()["error"]["code"] == "link_expired"

    def test_foh05_token_cannot_reach_another_locations_booking(
        self, api, tenant_a, tenant_b, venue
    ) -> None:
        make_floor(tenant_b)
        public_setup(tenant_b, "bravo-grill")
        reservation_id = book(api, tenant_a).json()["booking"]["id"]
        # A token (validly signed) naming location B but A's reservation finds nothing.
        forged = booking_token_for(tenant_b.location.id, reservation_id)
        assert api.get(manage(forged)).status_code == 404
        assert api.post(manage(forged, "cancel"), {}, format="json").status_code == 404
        assert Reservation.objects.get(pk=reservation_id).status == ReservationStatus.BOOKED


def make_floor_tables(tenant):
    from apps.floor.models import Table

    return None, {t.name: t for t in Table.objects.filter(location=tenant.location)}


def test_foh05_token_helpers_round_trip_and_reject_garbage() -> None:
    from apps.core import errors

    loc, res = uuid.uuid4(), uuid.uuid4()
    token = tokens.issue_booking_token(
        location_id=loc, reservation_id=res, expires_at=timezone.now() + timedelta(hours=1)
    )
    claim = tokens.read_booking_token(token)
    assert (claim.location_id, claim.reservation_id) == (loc, res)
    for bad in ("", "abc", token + "x"):
        with pytest.raises(errors.NotFound):
            tokens.read_booking_token(bad)
