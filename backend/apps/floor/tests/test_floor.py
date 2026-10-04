from datetime import timedelta

import pytest
from django.utils import timezone
from freezegun import freeze_time

from apps.core import errors
from apps.floor import selectors, services
from apps.floor.models import ReservationStatus, SeatingStatus, WaitlistStatus
from apps.guests.models import Guest
from apps.integrations import registry

from .factories import make_floor

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clear_sms():
    registry.fake_sms().outbox.clear()


def url(tenant, path: str) -> str:
    return f"/api/v1/locations/{tenant.location.id}/{path}"


def state(tenant, table) -> str:
    return next(
        r.state
        for r in selectors.floor_state(tenant.location, at=timezone.now())
        if r.table.id == table.id
    )


class TestPlanEditor:
    def test_foh01_layout_save_and_archive(self, tenant_a, client_for) -> None:
        plan, tables = make_floor(tenant_a)
        gm = client_for(tenant_a.user("gm"))
        body = {
            "tables": [
                {"id": str(tables["1"].id), "name": "1", "x": 40, "y": 60, "shape": "round"},
                {"name": "Patio 1", "zone": "patio", "seats_max": 2},
            ]
        }
        r = gm.put(url(tenant_a, f"floor/plans/{plan.id}/layout"), body, format="json")
        assert r.status_code == 200, r.content
        names = sorted(t["table"]["name"] for t in r.json()["tables"])
        assert names == ["1", "Patio 1"]
        assert (
            client_for(tenant_a.user("host"))
            .put(url(tenant_a, f"floor/plans/{plan.id}/layout"), body, format="json")
            .status_code
            == 403
        )

    def test_duplicate_table_names_rejected(self, tenant_a) -> None:
        plan, _ = make_floor(tenant_a)
        with pytest.raises(errors.ValidationError):
            services.save_layout(plan=plan, tables=[{"name": "A"}, {"name": "A"}])


class TestLiveFloor:
    def test_foh02_states_through_a_service(self, tenant_a) -> None:
        _, t = make_floor(tenant_a)
        loc = tenant_a.location
        assert state(tenant_a, t["12" if "12" in t else "1"]) == "available"
        seating = services.seat(
            location=loc, table_ids=[t["1"].id], covers=4, server_id=tenant_a.user("server").pk
        )
        assert state(tenant_a, t["1"]) == "seated"
        for s in (
            SeatingStatus.ORDERED,
            SeatingStatus.MAINS_OUT,
            SeatingStatus.CHECK_DROPPED,
            SeatingStatus.PAID,
        ):
            services.set_seating_status(seating_id=seating.id, location=loc, status=s)
            assert state(tenant_a, t["1"]) == s
        services.close_seating(seating_id=seating.id, location=loc)
        assert state(tenant_a, t["1"]) == "needs_cleaning"
        services.mark_table_clean(table=t["1"])
        assert state(tenant_a, t["1"]) == "available"

    def test_cannot_seat_occupied_table(self, tenant_a) -> None:
        _, t = make_floor(tenant_a)
        services.seat(location=tenant_a.location, table_ids=[t["1"].id], covers=2)
        with pytest.raises(errors.Conflict):
            services.seat(location=tenant_a.location, table_ids=[t["1"].id, t["2"].id], covers=6)

    def test_merge_and_transfer(self, tenant_a) -> None:
        _, t = make_floor(tenant_a)
        loc = tenant_a.location
        a = services.seat(location=loc, table_ids=[t["1"].id], covers=2)
        b = services.seat(location=loc, table_ids=[t["2"].id], covers=3)
        merged = services.merge_seatings(location=loc, into_id=a.id, from_id=b.id)
        assert merged.covers == 5 and {x.name for x in merged.tables.all()} == {"1", "2"}
        services.set_server(seating_id=a.id, location=loc, server_id=tenant_a.user("server").pk)
        assert selectors.get_seating(loc, a.id).server_id == tenant_a.user("server").pk


class TestReservations:
    def test_foh03_never_double_books_a_table(self, tenant_a) -> None:
        _, t = make_floor(tenant_a)
        start = timezone.now() + timedelta(days=1)
        services.create_reservation(
            location=tenant_a.location,
            data={
                "guest_name": "Ann",
                "guest_phone": "5550001111",
                "party_size": 2,
                "starts_at": start,
                "duration_minutes": 90,
                "table_ids": [t["1"].id],
            },
        )
        with pytest.raises(errors.Conflict) as exc:
            services.create_reservation(
                location=tenant_a.location,
                data={
                    "guest_name": "Ben",
                    "party_size": 2,
                    "starts_at": start + timedelta(minutes=60),
                    "table_ids": [t["1"].id],
                },
            )
        assert exc.value.code == "table_double_booked"
        # Back-to-back is fine (ranges are half-open).
        services.create_reservation(
            location=tenant_a.location,
            data={
                "guest_name": "Cat",
                "party_size": 2,
                "starts_at": start + timedelta(minutes=90),
                "duration_minutes": 60,
                "table_ids": [t["1"].id],
            },
        )

    def test_foh03_moving_into_an_overlap_is_rejected_and_cancel_frees_table(
        self, tenant_a
    ) -> None:
        _, t = make_floor(tenant_a)
        start = timezone.now() + timedelta(days=1)
        a = services.create_reservation(
            location=tenant_a.location,
            data={
                "guest_name": "Ann",
                "party_size": 2,
                "starts_at": start,
                "table_ids": [t["1"].id],
            },
        )
        b = services.create_reservation(
            location=tenant_a.location,
            data={
                "guest_name": "Ben",
                "party_size": 2,
                "starts_at": start + timedelta(hours=4),
                "table_ids": [t["1"].id],
            },
        )
        with pytest.raises(errors.Conflict):
            services.update_reservation(
                reservation=b, data={"starts_at": start + timedelta(minutes=30)}
            )
        services.cancel_reservation(reservation=a)
        services.update_reservation(
            reservation=b, data={"starts_at": start + timedelta(minutes=30)}
        )

    def test_foh03_capacity_per_slot_and_default_duration(self, tenant_a) -> None:
        services.update_settings(
            location=tenant_a.location,
            data={"max_covers_per_slot": 10, "durations": {"2": 75, "6": 120}},
        )
        start = (timezone.now() + timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
        r = services.create_reservation(
            location=tenant_a.location,
            data={"guest_name": "A", "party_size": 2, "starts_at": start},
        )
        assert r.duration_minutes == 75
        services.create_reservation(
            location=tenant_a.location,
            data={"guest_name": "B", "party_size": 8, "starts_at": start + timedelta(minutes=10)},
        )
        with pytest.raises(errors.BusinessRuleViolation) as exc:
            services.create_reservation(
                location=tenant_a.location,
                data={
                    "guest_name": "C",
                    "party_size": 1,
                    "starts_at": start + timedelta(minutes=14),
                },
            )
        assert exc.value.code == "slot_full"
        services.create_reservation(
            location=tenant_a.location,
            data={"guest_name": "D", "party_size": 4, "starts_at": start + timedelta(minutes=15)},
        )

    def test_j05_confirmation_reminder_arrival_seating_and_notes(
        self, tenant_a, django_capture_on_commit_callbacks
    ) -> None:
        _, t = make_floor(tenant_a)
        now = timezone.now()
        with django_capture_on_commit_callbacks(execute=True):
            r = services.create_reservation(
                location=tenant_a.location,
                data={
                    "guest_name": "Grace Hopper",
                    "guest_phone": "555 333 4444",
                    "party_size": 4,
                    "starts_at": now + timedelta(hours=26),
                    "notes": "anniversary, nut allergy",
                    "occasion": "anniversary",
                },
            )
        assert "booked for 4" in registry.fake_sms().outbox[-1].body
        with (
            freeze_time(now + timedelta(hours=3)),
            django_capture_on_commit_callbacks(execute=True),
        ):
            assert services.send_due_reminders() == 1
            assert services.send_due_reminders() == 0
        assert registry.fake_sms().outbox[-1].body.startswith("Reminder:")
        with freeze_time(r.starts_at + timedelta(minutes=20)):
            services.mark_arrived(reservation=r)
            r.refresh_from_db()
            assert r.is_late
            seating = services.seat(
                location=tenant_a.location, table_ids=[t["5"].id], covers=4, reservation_id=r.id
            )
        assert "nut allergy" in seating.notes
        r.refresh_from_db()
        assert r.status == ReservationStatus.SEATED
        services.close_seating(seating_id=seating.id, location=tenant_a.location)
        r.refresh_from_db()
        assert r.status == ReservationStatus.COMPLETED
        assert Guest.objects.get(pk=r.guest_id).visit_count == 1

    def test_j05_no_show_counted_on_guest(self, tenant_a) -> None:
        now = timezone.now()
        r = services.create_reservation(
            location=tenant_a.location,
            data={
                "guest_name": "Nora",
                "guest_phone": "5554445555",
                "party_size": 2,
                "starts_at": now + timedelta(hours=1),
            },
        )
        with pytest.raises(errors.BusinessRuleViolation):
            services.mark_no_show(reservation=r)
        with freeze_time(now + timedelta(hours=2)):
            services.mark_no_show(reservation=r)
        assert Guest.objects.get(pk=r.guest_id).no_show_count == 1

    def test_availability_excludes_held_tables(self, tenant_a, client_for) -> None:
        _, t = make_floor(tenant_a)
        start = timezone.now() + timedelta(days=2)
        services.create_reservation(
            location=tenant_a.location,
            data={"guest_name": "A", "party_size": 2, "starts_at": start, "table_ids": [t["1"].id]},
        )
        r = client_for(tenant_a.user("host")).get(
            url(tenant_a, "reservations/availability"),
            {"starts_at": start.isoformat(), "party_size": 2},
        )
        names = [x["name"] for x in r.json()["tables"]]
        assert "1" not in names and "2" in names


class TestWaitlist:
    def test_j06_waitlist_sms_notify_and_quoted_vs_actual(
        self, tenant_a, django_capture_on_commit_callbacks
    ) -> None:
        _, t = make_floor(tenant_a)
        now = timezone.now()
        with freeze_time(now), django_capture_on_commit_callbacks(execute=True):
            entry = services.add_to_waitlist(
                location=tenant_a.location,
                name="Walk In",
                phone="555-777-8888",
                party_size=2,
                quoted_minutes=20,
            )
        assert "#1 on the waitlist" in registry.fake_sms().outbox[-1].body
        with django_capture_on_commit_callbacks(execute=True):
            services.notify_table_ready(entry=entry)
        assert "table is ready" in registry.fake_sms().outbox[-1].body
        with freeze_time(now + timedelta(minutes=25)):
            services.seat(
                location=tenant_a.location,
                table_ids=[t["2"].id],
                covers=2,
                waitlist_entry_id=entry.id,
            )
        entry.refresh_from_db()
        assert entry.status == WaitlistStatus.SEATED
        assert (entry.quoted_minutes, entry.actual_wait_minutes) == (20, 25)

    def test_foh04_reply_c_cancels(self, tenant_a, api, django_capture_on_commit_callbacks) -> None:
        entry = services.add_to_waitlist(
            location=tenant_a.location,
            name="Al",
            phone="5559990000",
            party_size=3,
            quoted_minutes=15,
        )
        with django_capture_on_commit_callbacks(execute=True):
            r = api.post(
                "/api/v1/webhooks/sms",
                {"From": "+15559990000", "Body": " c "},
                HTTP_X_TWILIO_SIGNATURE="fake-webhook-secret",
            )
        assert r.status_code == 200
        entry.refresh_from_db()
        assert entry.status == WaitlistStatus.CANCELED and entry.cancel_source == "sms"
        assert "removed from the waitlist" in registry.fake_sms().outbox[-1].body


class TestApiPermissions:
    def test_host_seats_and_server_cannot_book(self, tenant_a, client_for) -> None:
        _, t = make_floor(tenant_a)
        host = client_for(tenant_a.user("host"))
        r = host.post(
            url(tenant_a, "floor/seatings"),
            {"table_ids": [str(t["3"].id)], "covers": 2},
            format="json",
        )
        assert r.status_code == 201
        floor = host.get(url(tenant_a, "floor")).json()
        assert next(x for x in floor["tables"] if x["table"]["name"] == "3")["state"] == "seated"
        body = {
            "guest_name": "X",
            "party_size": 2,
            "starts_at": (timezone.now() + timedelta(days=1)).isoformat(),
        }
        assert (
            client_for(tenant_a.user("server"))
            .post(url(tenant_a, "reservations"), body, format="json")
            .status_code
            == 403
        )
        assert host.post(url(tenant_a, "reservations"), body, format="json").status_code == 201

    def test_cross_org_ids_404(self, tenant_a, tenant_b, client_for) -> None:
        _, t = make_floor(tenant_a)
        r = services.create_reservation(
            location=tenant_a.location,
            data={
                "guest_name": "A",
                "party_size": 2,
                "starts_at": timezone.now() + timedelta(days=1),
            },
        )
        client = client_for(tenant_b.user("owner"))
        assert client.get(url(tenant_b, f"reservations/{r.id}")).status_code == 404
        assert (
            client.post(
                url(tenant_b, "floor/seatings"),
                {"table_ids": [str(t["1"].id)], "covers": 2},
                format="json",
            ).status_code
            == 404
        )
        assert client.post(url(tenant_b, f"floor/tables/{t['1'].id}/clean")).status_code == 404
        make_floor(tenant_b)
        body = {
            "guest_name": "B",
            "party_size": 2,
            "starts_at": (timezone.now() + timedelta(days=1)).isoformat(),
            "table_ids": [str(t["1"].id)],
        }
        assert client.post(url(tenant_b, "reservations"), body, format="json").status_code == 404
