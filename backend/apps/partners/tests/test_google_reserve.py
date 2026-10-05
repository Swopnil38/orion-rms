"""INT-09: Reserve with Google bookings and feed on the reservation services."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.floor import services as floor
from apps.floor.models import Reservation
from apps.guests.models import Guest
from apps.integrations import registry
from apps.partners import google, selectors, services
from apps.partners.models import JobStatus, OutboundJob

from .factories import SECRET, connect, signed

pytestmark = pytest.mark.django_db

DAY = (timezone.now() + timedelta(days=3)).date().isoformat()


@pytest.fixture(autouse=True)
def _frozen():
    registry.fake_google_reserve().reset()
    registry.fake_sms().outbox.clear()
    yield


def base(conn) -> str:
    return f"/api/v1/partners/google-reserve/{conn.store_id}"


def google_conn(tenant, **kw):
    return connect(tenant, "google_reserve", **kw)


def first_slot(api, conn, party: int = 2) -> str:
    r = signed(api, "POST", base(conn) + "/availability", {"date": DAY, "party_size": party})
    assert r.status_code == 200, r.content
    return r.json()["slots"][0]["starts_at"]


def book(api, conn, starts_at: str, *, token: str | None = None, party: int = 2, **kw):
    body = {
        "idempotency_token": token or uuid.uuid4().hex,
        "starts_at": starts_at,
        "party_size": party,
        "user": {"name": "Gina Google", "phone": "+15125550123", "email": "gina@example.com"},
    }
    body.update(kw)
    return signed(api, "POST", base(conn) + "/bookings", body)


class TestAvailability:
    def test_int09_slots_follow_service_hours_and_party_limits(self, tenant_a, api) -> None:
        conn = google_conn(
            tenant_a, options={"slot_minutes": 60, "service_start": "18:00", "service_end": "21:00"}
        )
        r = signed(api, "POST", base(conn) + "/availability", {"date": DAY, "party_size": 4})
        slots = r.json()["slots"]
        assert len(slots) == 3 and all(s["duration_minutes"] == 120 for s in slots)
        too_big = signed(api, "POST", base(conn) + "/availability", {"date": DAY, "party_size": 9})
        assert too_big.status_code == 400  # default max party is 8

    def test_int09_lead_time_hides_slots_too_soon(self, tenant_a, api) -> None:
        conn = google_conn(tenant_a, options={"lead_minutes": 100000})
        r = signed(
            api,
            "POST",
            base(conn) + "/availability",
            {"date": timezone.now().date().isoformat(), "party_size": 2},
        )
        assert r.json()["slots"] == []

    def test_int09_full_slots_are_not_offered(self, tenant_a, api) -> None:
        conn = google_conn(tenant_a)
        floor.update_settings(location=tenant_a.location, data={"max_covers_per_slot": 4})
        slot = first_slot(api, conn, party=2)
        assert book(api, conn, slot, party=4).status_code == 201
        r = signed(api, "POST", base(conn) + "/availability", {"date": DAY, "party_size": 2})
        assert slot not in [s["starts_at"] for s in r.json()["slots"]]


class TestBookings:
    def test_int09_create_maps_onto_a_reservation(self, tenant_a, api, client_for) -> None:
        conn = google_conn(tenant_a)
        slot = first_slot(api, conn)
        r = book(api, conn, slot, notes="Window please")
        assert r.status_code == 201, r.content
        body = r.json()
        res = Reservation.objects.get()
        assert (res.source, res.party_size, res.status) == ("google", 2, "booked")
        assert res.starts_at.isoformat().replace("+00:00", "") == slot.replace("+00:00", "")
        assert res.guest == Guest.objects.get(email="gina@example.com")
        assert body["booking_id"].startswith("gb_") and body["status"] == "booked"
        # the host sees it on the normal reservations screen
        host = client_for(tenant_a.user("host"))
        listed = host.get(f"/api/v1/locations/{tenant_a.location.id}/reservations?day={DAY}").json()
        assert [x["source"] for x in listed] == ["google"]
        gm = client_for(tenant_a.user("gm"))
        mine = gm.get(f"/api/v1/locations/{tenant_a.location.id}/partners/google-bookings").json()
        assert [m["booking_id"] for m in mine] == [body["booking_id"]]

    def test_int09_retried_create_is_idempotent(self, tenant_a, api) -> None:
        conn = google_conn(tenant_a)
        slot = first_slot(api, conn)
        a = book(api, conn, slot, token="tok-12345678")
        b = book(api, conn, slot, token="tok-12345678")
        assert (a.status_code, b.status_code) == (201, 200)
        assert a.json()["booking_id"] == b.json()["booking_id"]
        assert Reservation.objects.count() == 1

    def test_int09_slot_not_offered_and_party_limits_rejected(self, tenant_a, api) -> None:
        conn = google_conn(tenant_a)
        bad = book(api, conn, f"{DAY}T03:00:00Z")
        assert bad.status_code == 422 and bad.json()["error"]["code"] == "slot_unavailable"
        slot = first_slot(api, conn)
        assert book(api, conn, slot, party=12).status_code == 400
        assert not Reservation.objects.exists()

    def test_int09_full_slot_rejected(self, tenant_a, api) -> None:
        conn = google_conn(tenant_a)
        floor.update_settings(location=tenant_a.location, data={"max_covers_per_slot": 4})
        slot = first_slot(api, conn)
        assert book(api, conn, slot, party=4).status_code == 201
        full = book(api, conn, slot, party=2)
        assert full.status_code == 422 and full.json()["error"]["code"] == "slot_full"
        assert Reservation.objects.count() == 1

    def test_int09_guest_needs_name_or_phone(self, tenant_a, api) -> None:
        conn = google_conn(tenant_a)
        slot = first_slot(api, conn)
        r = book(api, conn, slot, user={})
        assert r.status_code == 400
        assert not Reservation.objects.exists()

    def test_int09_modify_and_cancel(self, tenant_a, api) -> None:
        conn = google_conn(tenant_a)
        slots = signed(
            api, "POST", base(conn) + "/availability", {"date": DAY, "party_size": 2}
        ).json()["slots"]
        booking = book(api, conn, slots[0]["starts_at"]).json()["booking_id"]
        path = f"{base(conn)}/bookings/{booking}"
        r = signed(api, "PATCH", path, {"party_size": 4, "starts_at": slots[2]["starts_at"]})
        assert r.status_code == 200, r.content
        res = Reservation.objects.get()
        assert res.party_size == 4 and res.starts_at.isoformat().startswith(
            slots[2]["starts_at"][:16]
        )
        off = signed(api, "PATCH", path, {"starts_at": f"{DAY}T03:00:00Z"})
        assert off.status_code == 422
        assert signed(api, "GET", path).json()["party_size"] == 4
        cancel = signed(api, "POST", path + "/cancel", {})
        assert cancel.status_code == 200 and cancel.json()["status"] == "canceled"
        again = signed(api, "POST", path + "/cancel", {})
        assert again.status_code == 200  # canceling twice is fine
        assert Reservation.objects.get().canceled_reason == "Canceled via Google"
        assert signed(api, "PATCH", path, {"party_size": 2}).status_code == 409

    def test_int09_unknown_booking_is_404(self, tenant_a, api) -> None:
        conn = google_conn(tenant_a)
        assert signed(api, "GET", f"{base(conn)}/bookings/gb_nope").status_code == 404


class TestSignedRequests:
    def test_int09_forged_signature_rejected(self, tenant_a, api) -> None:
        conn = google_conn(tenant_a)
        r = signed(
            api,
            "POST",
            base(conn) + "/availability",
            {"date": DAY, "party_size": 2},
            secret="forged",
        )
        assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_signature"
        assert (
            api.post(base(conn) + "/availability", {"date": DAY}, format="json").status_code == 401
        )

    def test_int09_stale_timestamp_rejected(self, tenant_a, api) -> None:
        conn = google_conn(tenant_a)
        old = int(timezone.now().timestamp()) - 3600
        r = signed(api, "GET", base(conn) + "/feed", timestamp=old)
        assert r.status_code == 401

    def test_int09_replayed_request_rejected(self, tenant_a, api) -> None:
        conn = google_conn(tenant_a)
        slot = first_slot(api, conn)
        body = {
            "idempotency_token": "tok-replay-1",
            "starts_at": slot,
            "party_size": 2,
            "user": {"name": "Gina"},
        }
        assert signed(api, "POST", base(conn) + "/bookings", body, nonce="n-1").status_code == 201
        replay = signed(api, "POST", base(conn) + "/bookings", body, nonce="n-1")
        assert replay.status_code == 401  # same signature (same nonce) cannot be reused
        assert Reservation.objects.count() == 1
        assert services.purge_nonces(now=timezone.now() + timedelta(hours=1)) >= 1

    def test_int09_tampered_body_rejected(self, tenant_a, api) -> None:
        import json

        from apps.integrations import signing

        conn = google_conn(tenant_a)
        slot = first_slot(api, conn)
        body = json.dumps(
            {
                "idempotency_token": "tok-tamper-1",
                "starts_at": slot,
                "party_size": 2,
                "user": {"name": "G"},
            }
        ).encode()
        header = signing.sign(
            SECRET, method="POST", path=base(conn) + "/bookings", body=body, nonce="n-t"
        )
        evil = body.replace(b'"party_size": 2', b'"party_size": 8')
        r = api.post(
            base(conn) + "/bookings",
            data=evil,
            content_type="application/json",
            HTTP_X_ORION_SIGNATURE=header,
        )
        assert r.status_code == 401

    def test_int09_enablement_is_per_location(self, tenant_a, api) -> None:
        conn = google_conn(tenant_a)
        services.update_connection(connection=conn, data={"enabled": False})
        r = signed(api, "POST", base(conn) + "/availability", {"date": DAY, "party_size": 2})
        assert r.status_code == 401
        # and a delivery connection's store id is not a Google store
        uber = connect(tenant_a, "ubereats", store_id="uber-1")
        r = signed(
            api,
            "POST",
            f"/api/v1/partners/google-reserve/{uber.store_id}/availability",
            {"date": DAY, "party_size": 2},
        )
        assert r.status_code == 401


class TestCrossTenant:
    def test_int09_other_tenants_secret_rejected(self, tenant_a, tenant_b, api) -> None:
        conn_a = google_conn(tenant_a, secret="secret-a")
        google_conn(tenant_b, secret="secret-b")
        r = signed(
            api,
            "POST",
            base(conn_a) + "/availability",
            {"date": DAY, "party_size": 2},
            secret="secret-b",
        )
        assert r.status_code == 401

    def test_int09_cannot_touch_another_tenants_booking(self, tenant_a, tenant_b, api) -> None:
        conn_a = google_conn(tenant_a, secret="secret-a")
        conn_b = google_conn(tenant_b, secret="secret-b")
        slot = signed(
            api,
            "POST",
            base(conn_a) + "/availability",
            {"date": DAY, "party_size": 2},
            secret="secret-a",
        ).json()["slots"][0]["starts_at"]
        r = signed(
            api,
            "POST",
            base(conn_a) + "/bookings",
            {
                "idempotency_token": "tok-aaaaaaaa",
                "starts_at": slot,
                "party_size": 2,
                "user": {"name": "A"},
            },
            secret="secret-a",
        )
        booking = r.json()["booking_id"]
        # tenant B (valid on its own store) names A's booking id: it does not exist for B
        path = f"{base(conn_b)}/bookings/{booking}"
        assert signed(api, "GET", path, secret="secret-b").status_code == 404
        assert signed(api, "POST", path + "/cancel", {}, secret="secret-b").status_code == 404
        assert signed(api, "PATCH", path, {"party_size": 3}, secret="secret-b").status_code == 404
        assert Reservation.objects.get().status == "booked"
        # same idempotency token under B creates B's own booking, not A's
        slot_b = signed(
            api,
            "POST",
            base(conn_b) + "/availability",
            {"date": DAY, "party_size": 2},
            secret="secret-b",
        ).json()["slots"][0]["starts_at"]
        rb = signed(
            api,
            "POST",
            base(conn_b) + "/bookings",
            {
                "idempotency_token": "tok-aaaaaaaa",
                "starts_at": slot_b,
                "party_size": 2,
                "user": {"name": "B"},
            },
            secret="secret-b",
        )
        assert rb.status_code == 201 and rb.json()["booking_id"] != booking
        assert Reservation.objects.filter(organization_id=tenant_b.org.id).count() == 1

    def test_int09_manager_api_is_tenant_isolated(
        self, tenant_a, tenant_b, api, client_for
    ) -> None:
        conn = google_conn(tenant_a)
        slot = first_slot(api, conn)
        book(api, conn, slot)
        owner_b = client_for(tenant_b.user("owner"))
        assert (
            owner_b.get(
                f"/api/v1/locations/{tenant_a.location.id}/partners/google-bookings"
            ).status_code
            == 404
        )
        assert (
            owner_b.get(f"/api/v1/locations/{tenant_b.location.id}/partners/google-bookings").json()
            == []
        )


class TestFeed:
    def test_int09_feed_lists_merchant_service_and_open_slots(self, tenant_a, api) -> None:
        conn = google_conn(tenant_a, options={"horizon_days": 5})
        floor.update_settings(location=tenant_a.location, data={"max_covers_per_slot": 4})
        slot = first_slot(api, conn)
        book(api, conn, slot, party=4)
        r = signed(api, "GET", base(conn) + "/feed")
        assert r.status_code == 200, r.content
        feed = r.json()
        assert feed["merchants"][0]["merchant_id"] == conn.store_id
        assert feed["merchants"][0]["name"] == tenant_a.location.name
        assert feed["services"][0]["max_party_size"] == 8
        starts = [a["start"] for a in feed["availability"]]
        assert slot not in starts and starts  # the full slot is withheld
        assert all(a["spots_open"] == 4 for a in feed["availability"])

    def test_int09_feed_upload_queues_retries_and_dedupes(
        self, tenant_a, django_capture_on_commit_callbacks
    ) -> None:
        conn = google_conn(tenant_a, options={"horizon_days": 1})
        fake = registry.fake_google_reserve()
        fake.fail_next = 1
        with django_capture_on_commit_callbacks(execute=True):
            assert google.request_feed(connection=conn) is True
            assert google.request_feed(connection=conn) is False  # one already waiting
        job = OutboundJob.objects.get()
        assert (job.status, job.attempts) == (JobStatus.PENDING, 1)
        assert services.process_due_jobs(now=timezone.now() + timedelta(minutes=2)) == 1
        ((merchant, feed),) = fake.feeds
        assert merchant == conn.store_id and feed["availability"]
        conn.refresh_from_db()
        assert conn.last_feed_at is not None

    def test_int09_beat_task_queues_feeds_for_enabled_connections_only(
        self, tenant_a, tenant_b, django_capture_on_commit_callbacks
    ) -> None:
        from apps.partners import tasks

        on = google_conn(tenant_a)
        off = google_conn(tenant_b)
        services.update_connection(connection=off, data={"enabled": False})
        with django_capture_on_commit_callbacks(execute=True):
            assert tasks.refresh_google_feeds() == 1
        assert OutboundJob.objects.get().connection_id == on.id
        assert [c.id for c in selectors.google_connections()] == [on.id]
        assert len(registry.fake_google_reserve().feeds) == 1

    def test_int09_connection_options_validated(self, tenant_a, client_for) -> None:
        gm = client_for(tenant_a.user("gm"))
        url = f"/api/v1/locations/{tenant_a.location.id}/partners/connections"
        bad = gm.post(
            url,
            {
                "provider": "google_reserve",
                "store_id": "g1",
                "options": {"service_start": "23:00", "service_end": "22:00"},
            },
            format="json",
        )
        assert bad.status_code == 400
        ok = gm.post(
            url,
            {"provider": "google_reserve", "store_id": "g1", "options": {"max_party_size": 6}},
            format="json",
        )
        assert ok.status_code == 201
        assert ok.json()["webhook_path"] == "/api/v1/partners/google-reserve/g1/"
