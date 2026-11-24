"""INT-04 / POS-07: ESC/POS print bridge. No test opens a socket; the bridge talks to the API
through the test client and to a fake printer."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
from django.utils import timezone
from freezegun import freeze_time

from apps.core import errors
from apps.integrations.printing.bridge import Bridge
from apps.integrations.printing.escpos import CUT, DRAWER_KICK, Escpos, clean
from apps.integrations.printing.transport import FakeTransport
from apps.kitchen import services as kitchen_services
from apps.kitchen.models import Ticket
from apps.kitchen.tests.factories import make_stations
from apps.menu.tests.factories import make_menu
from apps.orders import services as orders
from apps.payments import services as payments
from apps.payments.tests.factories import open_drawer, ready_check
from apps.printing import selectors, services
from apps.printing.models import JobStatus, PrintJob

pytestmark = pytest.mark.django_db


def url(tenant, path: str) -> str:
    return f"/api/v1/locations/{tenant.location.id}/print/{path}"


def key() -> dict[str, str]:
    return {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}


@pytest.fixture
def menu(tenant_a):
    return make_menu(tenant_a)


def make_printer(tenant: Any, **data: Any):
    body = {"name": "Front", "kind": "receipt", "width": 42, **data}
    return services.create_printer(location=tenant.location, data=body, actor=tenant.user("gm"))


def paid_check(tenant: Any, menu: Any, *, cash: bool):
    check = ready_check(tenant, menu)
    if cash:
        open_drawer(tenant)
        payments.pay_cash(
            location=tenant.location,
            check_id=check.id,
            amount=973,
            tendered=1000,
            actor=tenant.user("cashier"),
        )
    return check


def text_of(job: PrintJob) -> str:
    return bytes(job.data).decode("cp437", errors="replace")


# --- ESC/POS builder -----------------------------------------------------------------------------


class TestEscpos:
    def test_int04_untrusted_text_cannot_inject_commands(self) -> None:
        job = Escpos(42).line("Burger\x1bp\x00\x19\xfa\x1d\x56\x42 + \x07bell")
        data = bytes(job)
        assert DRAWER_KICK not in data and CUT not in data
        assert b"\x1bp" not in data[4:]  # only the init sequence carries ESC

    def test_int04_unprintable_characters_are_replaced_not_dropped_silently(self) -> None:
        assert clean("Café • ’x’ 中") == "Café * 'x' ?"

    def test_int04_columns_wrap_and_right_align_to_the_paper_width(self) -> None:
        data = bytes(Escpos(32).columns("2 x Extremely long burger name with extras", "$19.00"))
        rows = data.split(b"\n")[:-1]
        assert all(len(r) <= 32 + 4 for r in rows[:1])  # the init bytes ride on row 1
        assert rows[-1].endswith(b"$19.00") and len(rows[-1]) == 32

    def test_int04_width_must_be_a_supported_paper(self) -> None:
        with pytest.raises(ValueError):
            Escpos(40)


# --- Printers ------------------------------------------------------------------------------------


class TestPrinters:
    def test_int04_token_is_shown_once_and_only_its_hash_is_stored(self, tenant_a) -> None:
        printer, token = make_printer(tenant_a)
        assert token.startswith("ob_") and token not in printer.token_hash
        assert selectors.printer_by_token(token) == printer
        assert selectors.printer_by_token(token + "x") is None
        assert selectors.printer_by_token("garbage") is None

    def test_int04_rotating_the_token_revokes_the_old_one(self, tenant_a) -> None:
        printer, old = make_printer(tenant_a)
        printer, new = services.rotate_token(printer=printer, actor=tenant_a.user("gm"))
        assert selectors.printer_by_token(old) is None
        assert selectors.printer_by_token(new) == printer

    def test_int04_switched_off_printer_token_and_jobs_are_refused(self, tenant_a, menu) -> None:
        printer, token = make_printer(tenant_a)
        services.update_printer(
            printer=printer, data={"is_active": False}, actor=tenant_a.user("gm")
        )
        assert selectors.printer_by_token(token) is None
        check = paid_check(tenant_a, menu, cash=False)
        with pytest.raises(errors.BusinessRuleViolation) as exc:
            services.enqueue_receipt(
                location=tenant_a.location,
                check_id=check.id,
                printer_id=printer.id,
                actor=tenant_a.user("cashier"),
            )
        assert exc.value.code == "printer_inactive"

    def test_int04_bad_width_and_duplicate_name_are_rejected(self, tenant_a) -> None:
        make_printer(tenant_a)
        with pytest.raises(errors.ValidationError):
            make_printer(tenant_a, name="Other", width=40)
        with pytest.raises(errors.Conflict):
            make_printer(tenant_a)

    def test_int04_printer_changes_are_audited(self, tenant_a) -> None:
        from apps.audit.models import AuditEntry

        printer, _ = make_printer(tenant_a)
        services.rotate_token(printer=printer, actor=tenant_a.user("gm"))
        actions = set(AuditEntry.objects.values_list("action", flat=True))
        assert {"printing.printer_created", "printing.token_rotated"} <= actions
        assert not any(  # the token itself is never written to the audit log
            "ob_" in str(e.after) for e in AuditEntry.objects.filter(action__startswith="printing")
        )


# --- Rendering and enqueue -----------------------------------------------------------------------


class TestEnqueue:
    def test_pos07_receipt_job_carries_the_check_totals(self, tenant_a, menu) -> None:
        make_printer(tenant_a)
        check = paid_check(tenant_a, menu, cash=True)
        job = services.enqueue_receipt(
            location=tenant_a.location, check_id=check.id, actor=tenant_a.user("cashier")
        )
        text = text_of(job)
        assert "Fries" in text and "Soda" in text
        assert "$9.73" in text and "Total" in text and "Change" in text
        assert bytes(job.data).endswith(CUT)
        assert job.status == JobStatus.QUEUED and job.ref_id == check.id

    def test_pos07_drawer_kicks_only_for_cash_on_a_drawer_printer(self, tenant_a, menu) -> None:
        make_printer(tenant_a, opens_drawer=True)
        cash = paid_check(tenant_a, menu, cash=True)
        loc, actor = tenant_a.location, tenant_a.user("cashier")
        assert DRAWER_KICK in bytes(
            services.enqueue_receipt(location=loc, check_id=cash.id, actor=actor).data
        )
        unpaid = paid_check(tenant_a, menu, cash=False)
        assert DRAWER_KICK not in bytes(
            services.enqueue_receipt(location=loc, check_id=unpaid.id, actor=actor).data
        )
        forced = services.enqueue_receipt(
            location=loc, check_id=unpaid.id, actor=actor, open_drawer=True
        )
        assert DRAWER_KICK in bytes(forced.data)

    def test_pos07_replay_with_the_same_key_prints_once(self, tenant_a, menu) -> None:
        make_printer(tenant_a)
        check = paid_check(tenant_a, menu, cash=False)
        args = {"location": tenant_a.location, "check_id": check.id, "dedupe_key": "k1"}
        first = services.enqueue_receipt(actor=tenant_a.user("cashier"), **args)
        again = services.enqueue_receipt(actor=tenant_a.user("cashier"), **args)
        assert first.id == again.id and PrintJob.objects.count() == 1
        other = services.enqueue_receipt(
            actor=tenant_a.user("cashier"), **{**args, "dedupe_key": "k2"}
        )
        assert other.id != first.id  # a deliberate reprint is a new job

    def test_pos07_no_printer_is_a_clear_error(self, tenant_a, menu) -> None:
        check = paid_check(tenant_a, menu, cash=False)
        with pytest.raises(errors.BusinessRuleViolation) as exc:
            services.enqueue_receipt(
                location=tenant_a.location, check_id=check.id, actor=tenant_a.user("cashier")
            )
        assert exc.value.code == "no_printer"

    def test_pos07_wrong_printer_type_is_refused(self, tenant_a, menu) -> None:
        kitchen, _ = make_printer(tenant_a, name="Pass", kind="kitchen")
        check = paid_check(tenant_a, menu, cash=False)
        with pytest.raises(errors.ValidationError):
            services.enqueue_receipt(
                location=tenant_a.location,
                check_id=check.id,
                printer_id=kitchen.id,
                actor=tenant_a.user("cashier"),
            )

    def test_pos07_kitchen_chit_goes_to_the_stations_printer_and_lists_the_item(
        self, tenant_a, menu, django_capture_on_commit_callbacks
    ) -> None:
        stations = make_stations(tenant_a, expo=False)
        any_station, _ = make_printer(tenant_a, name="Pass", kind="kitchen")
        fry, _ = make_printer(
            tenant_a, name="Fry printer", kind="kitchen", station_id=stations["fry"].id
        )
        server = tenant_a.user("server")
        with django_capture_on_commit_callbacks(execute=True):
            check = orders.open_check(location=tenant_a.location, actor=server, table_label="12")
            check = orders.add_items(
                check=check,
                items=[{"item_id": menu.fries.id, "notes": "extra crispy", "allergy": "nuts"}],
                actor=server,
            )
            orders.send_items(check=check, actor=server)
        ticket = Ticket.objects.get(station=stations["fry"])
        job = services.enqueue_chit(
            location=tenant_a.location, ticket_id=ticket.id, actor=tenant_a.user("chef")
        )
        assert job.printer_id == fry.id != any_station.id
        text = text_of(job)
        assert "1 x Fries" in text and "extra crispy" in text and "ALLERGY: nuts" in text
        assert "12" in text and "Fry" in text

    def test_pos07_voided_chit_lines_are_left_out(
        self, tenant_a, menu, django_capture_on_commit_callbacks
    ) -> None:
        stations = make_stations(tenant_a, expo=False)
        make_printer(tenant_a, name="Pass", kind="kitchen")
        server = tenant_a.user("server")
        with django_capture_on_commit_callbacks(execute=True):
            check = orders.open_check(location=tenant_a.location, actor=server)
            check = orders.add_items(check=check, items=[{"item_id": menu.fries.id}], actor=server)
            check = orders.send_items(check=check, actor=server)
        ticket = Ticket.objects.get(station=stations["fry"])
        ticket.items.update(status="voided")
        job = services.enqueue_chit(
            location=tenant_a.location, ticket_id=ticket.id, actor=tenant_a.user("chef")
        )
        assert "Fries" not in text_of(job)
        assert kitchen_services  # (module imported for the boundary: chits come from tickets)


# --- Queue: claim, lease, retry ------------------------------------------------------------------


class TestQueue:
    def queued(self, tenant: Any, count: int = 1):
        printer, token = make_printer(tenant)
        jobs = [
            services.enqueue_test(printer=printer, actor=tenant.user("gm")) for _ in range(count)
        ]
        return printer, token, jobs

    def test_int04_claim_leases_jobs_oldest_first_and_never_twice(self, tenant_a) -> None:
        printer, _, jobs = self.queued(tenant_a, 3)
        first = services.claim_jobs(printer=printer, limit=2)
        assert [j.id for j in first] == [jobs[0].id, jobs[1].id]
        assert all(j.status == JobStatus.CLAIMED and j.attempts == 1 for j in first)
        second = services.claim_jobs(printer=printer, limit=5)
        assert [j.id for j in second] == [jobs[2].id]  # leased jobs are not handed out again
        assert services.claim_jobs(printer=printer) == []

    def test_int04_claim_only_returns_this_printers_jobs(self, tenant_a, tenant_b) -> None:
        mine, _, _ = self.queued(tenant_a)
        other, _ = make_printer(tenant_b)
        services.enqueue_test(printer=other, actor=tenant_b.user("gm"))
        assert len(services.claim_jobs(printer=mine)) == 1
        assert PrintJob.objects.filter(printer=other, status=JobStatus.QUEUED).count() == 1

    def test_int04_job_is_offered_again_after_the_lease_expires(self, tenant_a) -> None:
        printer, _, (job,) = self.queued(tenant_a)
        with freeze_time(timezone.now()) as frozen:
            assert len(services.claim_jobs(printer=printer)) == 1
            frozen.tick(timedelta(seconds=30))
            assert services.claim_jobs(printer=printer) == []
            frozen.tick(timedelta(seconds=61))
            again = services.claim_jobs(printer=printer)
        assert [j.id for j in again] == [job.id] and again[0].attempts == 2

    def test_int04_success_is_final_and_a_repeat_report_changes_nothing(self, tenant_a) -> None:
        printer, _, (job,) = self.queued(tenant_a)
        services.claim_jobs(printer=printer)
        done = services.report_result(printer=printer, job_id=job.id, ok=True)
        assert done.status == JobStatus.DONE and done.printed_at is not None
        stale = services.report_result(printer=printer, job_id=job.id, ok=False, error="late")
        assert stale.status == JobStatus.DONE and stale.last_error == ""

    def test_int04_failure_backs_off_then_dies_after_five_attempts(self, tenant_a) -> None:
        printer, _, (job,) = self.queued(tenant_a)
        with freeze_time(timezone.now()) as frozen:
            for attempt in range(1, services.MAX_ATTEMPTS + 1):
                frozen.tick(timedelta(hours=1))
                (claimed,) = services.claim_jobs(printer=printer)
                assert claimed.attempts == attempt
                result = services.report_result(
                    printer=printer, job_id=job.id, ok=False, error="paper out"
                )
                if attempt < services.MAX_ATTEMPTS:
                    assert result.status == JobStatus.QUEUED
                    assert result.available_at > timezone.now()
                    assert services.claim_jobs(printer=printer) == []  # still backing off
        assert result.status == JobStatus.DEAD and result.last_error == "paper out"

    def test_int04_retry_revives_only_a_dead_job(self, tenant_a) -> None:
        _, _, (job,) = self.queued(tenant_a)
        manager = tenant_a.user("gm")
        with pytest.raises(errors.InvalidTransition):
            services.retry_job(job=job, actor=manager)
        PrintJob.objects.filter(pk=job.pk).update(status=JobStatus.DEAD, attempts=5)
        revived = services.retry_job(job=job, actor=manager)
        assert revived.status == JobStatus.QUEUED and revived.attempts == 0

    def test_int04_report_for_another_printers_job_is_not_found(self, tenant_a, tenant_b) -> None:
        _, _, (job,) = self.queued(tenant_a)
        other, _ = make_printer(tenant_b)
        with pytest.raises(errors.NotFound):
            services.report_result(printer=other, job_id=job.id, ok=True)
        with pytest.raises(errors.NotFound):
            services.report_result(printer=other, job_id="not-a-uuid", ok=True)


# --- API -----------------------------------------------------------------------------------------


class TestApi:
    def test_int04_manage_permission_gates_printer_setup(self, tenant_a, client_for) -> None:
        body = {"name": "Bar", "kind": "receipt", "width": 32}
        denied = client_for(tenant_a.user("cashier")).post(
            url(tenant_a, "printers"), body, format="json"
        )
        assert denied.status_code == 403
        r = client_for(tenant_a.user("gm")).post(url(tenant_a, "printers"), body, format="json")
        assert r.status_code == 201, r.content
        assert r.json()["bridge_token"].startswith("ob_") and r.json()["width"] == 32
        listing = client_for(tenant_a.user("cashier")).get(url(tenant_a, "printers"))
        assert listing.status_code == 200
        assert "bridge_token" not in listing.json()[0]
        assert listing.json()[0]["queued"] == 0

    def test_int04_non_service_roles_cannot_print(self, tenant_a, menu, client_for) -> None:
        make_printer(tenant_a)
        check = paid_check(tenant_a, menu, cash=False)
        for role in ("host", "staff"):
            r = client_for(tenant_a.user(role)).post(
                url(tenant_a, "receipts"), {"check_id": str(check.id)}, format="json", **key()
            )
            assert r.status_code == 403, role

    def test_pos07_print_receipt_over_api_replays_safely(self, tenant_a, menu, client_for) -> None:
        make_printer(tenant_a)
        check = paid_check(tenant_a, menu, cash=False)
        client = client_for(tenant_a.user("cashier"))
        headers = key()
        body = {"check_id": str(check.id)}
        r1 = client.post(url(tenant_a, "receipts"), body, format="json", **headers)
        r2 = client.post(url(tenant_a, "receipts"), body, format="json", **headers)
        assert r1.status_code == 201, r1.content
        assert r1.json() == r2.json() and PrintJob.objects.count() == 1
        assert r1.json()["status"] == "queued" and r1.json()["title"].startswith("Check #")
        no_key = client.post(url(tenant_a, "receipts"), body, format="json")
        assert no_key.status_code == 400

    def test_int04_other_org_cannot_see_print_a_check_or_touch_a_printer(
        self, tenant_a, tenant_b, menu, client_for
    ) -> None:
        printer, _ = make_printer(tenant_a)
        job = services.enqueue_test(printer=printer, actor=tenant_a.user("gm"))
        check = paid_check(tenant_a, menu, cash=False)
        intruder = client_for(tenant_b.user("owner"))
        # Org B's own location, Org A's ids.
        mine = lambda p: url(tenant_b, p)  # noqa: E731
        assert intruder.get(mine("printers")).json() == []
        assert intruder.get(mine("jobs")).json() == []
        patch = intruder.patch(mine(f"printers/{printer.id}"), {"name": "x"}, format="json")
        assert patch.status_code == 404
        assert intruder.post(mine(f"printers/{printer.id}/token"), {}).status_code == 404
        assert intruder.post(mine(f"printers/{printer.id}/test"), {}).status_code == 404
        assert intruder.post(mine(f"jobs/{job.id}/retry"), {}).status_code == 404
        make_printer(tenant_b)
        r = intruder.post(mine("receipts"), {"check_id": str(check.id)}, format="json", **key())
        assert r.status_code == 404  # another org's check
        # Org A's location, Org B's user.
        assert intruder.get(url(tenant_a, "printers")).status_code == 404

    def test_int04_printer_in_another_location_of_the_same_org_is_not_found(
        self, tenant_a, menu, client_for
    ) -> None:
        from apps.tenancy import services as tenancy

        other_location = tenancy.create_location(brand=tenant_a.location.brand, name="Second")
        elsewhere, _ = services.create_printer(
            location=other_location,
            data={"name": "Other", "kind": "receipt", "width": 42},
            actor=tenant_a.user("owner"),
        )
        check = paid_check(tenant_a, menu, cash=False)
        r = client_for(tenant_a.user("owner")).post(
            url(tenant_a, "receipts"),
            {"check_id": str(check.id), "printer_id": str(elsewhere.id)},
            format="json",
            **key(),
        )
        assert r.status_code == 404

    def test_int04_job_list_filters_by_status(self, tenant_a, client_for) -> None:
        printer, _ = make_printer(tenant_a)
        done = services.enqueue_test(printer=printer, actor=tenant_a.user("gm"))
        services.enqueue_test(printer=printer, actor=tenant_a.user("gm"))
        services.claim_jobs(printer=printer, limit=1)
        services.report_result(printer=printer, job_id=done.id, ok=True)
        client = client_for(tenant_a.user("shift_manager"))
        rows = client.get(url(tenant_a, "jobs?status=queued")).json()
        assert len(rows) == 1 and rows[0]["printer_name"] == "Front"


# --- Bridge protocol and client ------------------------------------------------------------------


def bearer(token: str) -> dict[str, str]:
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


class TestBridgeApi:
    def test_int04_bridge_needs_a_valid_token(self, tenant_a, api) -> None:
        _, token = make_printer(tenant_a)
        for headers in ({}, bearer("ob_nope"), {"HTTP_AUTHORIZATION": f"Basic {token}"}):
            r = api.get("/api/v1/print-bridge/jobs", **headers)
            assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_signature"
        r = api.post(
            f"/api/v1/print-bridge/jobs/{uuid.uuid4()}/result", {"ok": True}, format="json"
        )
        assert r.status_code == 401

    def test_int04_bridge_poll_returns_base64_jobs_and_marks_the_printer_seen(
        self, tenant_a, api
    ) -> None:
        import base64

        printer, token = make_printer(tenant_a)
        job = services.enqueue_test(printer=printer, actor=tenant_a.user("gm"))
        r = api.get("/api/v1/print-bridge/jobs?limit=3", **bearer(token))
        assert r.status_code == 200, r.content
        (row,) = r.json()["jobs"]
        assert row["id"] == str(job.id) and row["attempt"] == 1
        assert base64.b64decode(row["escpos_b64"]) == bytes(job.data)
        printer.refresh_from_db()
        assert printer.last_seen_at is not None

    def test_int04_one_printers_token_cannot_report_another_printers_job(
        self, tenant_a, tenant_b, api
    ) -> None:
        printer, _ = make_printer(tenant_a)
        job = services.enqueue_test(printer=printer, actor=tenant_a.user("gm"))
        _, other_token = make_printer(tenant_b)
        r = api.post(
            f"/api/v1/print-bridge/jobs/{job.id}/result",
            {"ok": True},
            format="json",
            **bearer(other_token),
        )
        assert r.status_code == 404
        job.refresh_from_db()
        assert job.status == JobStatus.QUEUED

    def test_int04_bridge_client_prints_and_reports_with_the_fake_printer(
        self, tenant_a, api
    ) -> None:
        printer, token = make_printer(tenant_a)
        job = services.enqueue_test(printer=printer, actor=tenant_a.user("gm"))

        def http(method: str, path: str, body: dict[str, Any] | None):
            r = getattr(api, method.lower())(path, body, format="json", **bearer(token))
            return r.status_code, r.json()

        fake = FakeTransport()
        assert Bridge(http, fake).poll_once() == 1
        assert fake.sent == [bytes(job.data)]
        job.refresh_from_db()
        assert job.status == JobStatus.DONE
        assert Bridge(http, fake).poll_once() == 0 and len(fake.sent) == 1

    def test_int04_bridge_client_reports_a_printer_that_is_offline(self, tenant_a, api) -> None:
        printer, token = make_printer(tenant_a)
        job = services.enqueue_test(printer=printer, actor=tenant_a.user("gm"))

        def http(method: str, path: str, body: dict[str, Any] | None):
            r = getattr(api, method.lower())(path, body, format="json", **bearer(token))
            return r.status_code, r.json()

        assert Bridge(http, FakeTransport(fail=True)).poll_once() == 1
        job.refresh_from_db()
        assert job.status == JobStatus.QUEUED and "offline" in job.last_error
        assert job.available_at > timezone.now()

    def test_int04_bridge_client_stops_on_a_rejected_token(self) -> None:
        with pytest.raises(PermissionError):
            Bridge(lambda m, p, b: (401, {}), FakeTransport()).poll_once()

    def test_pos07_kds_device_can_print_a_chit_for_its_own_location_only(
        self, tenant_a, tenant_b, menu, django_capture_on_commit_callbacks
    ) -> None:
        from django.conf import settings
        from rest_framework.test import APIClient

        from apps.tenancy import services as tenancy

        stations = make_stations(tenant_a, expo=False)
        make_printer(tenant_a, name="Pass", kind="kitchen")
        server = tenant_a.user("server")
        with django_capture_on_commit_callbacks(execute=True):
            check = orders.open_check(location=tenant_a.location, actor=server, table_label="9")
            check = orders.add_items(check=check, items=[{"item_id": menu.fries.id}], actor=server)
            orders.send_items(check=check, actor=server)
        ticket = Ticket.objects.get(station=stations["fry"])
        issued = tenancy.issue_device_code(
            location=tenant_a.location, kind="kds", actor=tenant_a.user("gm")
        )
        registered = tenancy.register_device(code=issued.code, name="Fry screen")
        device = APIClient()
        device.cookies[settings.ORION_DEVICE_COOKIE] = registered.token

        ok = device.post(
            url(tenant_a, "chits"), {"ticket_id": str(ticket.id)}, format="json", **key()
        )
        assert ok.status_code == 201, ok.content
        # Not the printer admin screens, and not another location.
        denied = device.post(
            url(tenant_a, "printers"), {"name": "x", "kind": "kitchen"}, format="json"
        )
        assert denied.status_code in (401, 403)
        assert device.get(url(tenant_b, "printers")).status_code == 401


# --- Browser drivers (INT-04): the POS/KDS prints over the printer's HTTP API ---------------------


class TestBrowserDriver:
    def epson(self, tenant: Any, **data: Any):
        return make_printer(tenant, driver="epson_epos", host="192.168.1.50", **data)

    def test_int04_http_driver_needs_an_address_and_a_sane_one(self, tenant_a) -> None:
        with pytest.raises(errors.ValidationError):
            make_printer(tenant_a, driver="star_webprnt")
        with pytest.raises(errors.ValidationError):
            make_printer(tenant_a, driver="epson_epos", host="http://x/y")
        printer, _ = self.epson(tenant_a)
        assert printer.driver == "epson_epos" and printer.use_https is False
        with pytest.raises(errors.ValidationError):
            services.update_printer(
                printer=printer, data={"driver": "bridge", "host": "bad host"}, actor=None
            )

    def test_int04_bridge_stays_away_until_the_browser_had_its_chance(self, tenant_a) -> None:
        printer, _ = self.epson(tenant_a)
        job = services.enqueue_test(printer=printer, actor=tenant_a.user("gm"))
        assert services.claim_jobs(printer=printer) == []
        later = timezone.now() + services.BROWSER_GRACE + timedelta(seconds=1)
        assert [j.id for j in services.claim_jobs(printer=printer, now=later)] == [job.id]

    def test_int04_browser_claim_then_success_is_final_and_never_reaches_the_bridge(
        self, tenant_a
    ) -> None:
        printer, _ = self.epson(tenant_a)
        job = services.enqueue_test(printer=printer, actor=tenant_a.user("gm"))
        claimed = services.claim_for_browser(location=tenant_a.location, job_id=job.id)
        assert claimed.status == JobStatus.CLAIMED
        with pytest.raises(errors.Conflict):  # a second screen cannot print it at once
            services.claim_for_browser(location=tenant_a.location, job_id=job.id)
        done = services.report_browser_result(location=tenant_a.location, job_id=job.id, ok=True)
        again = services.report_browser_result(
            location=tenant_a.location, job_id=job.id, ok=False, error="late"
        )
        assert done.status == again.status == JobStatus.DONE and again.last_error == ""
        far = timezone.now() + timedelta(hours=1)
        assert services.claim_jobs(printer=printer, now=far) == []

    def test_int04_browser_failure_hands_the_job_to_the_bridge_at_once(self, tenant_a) -> None:
        printer, _ = self.epson(tenant_a)
        job = services.enqueue_test(printer=printer, actor=tenant_a.user("gm"))
        services.claim_for_browser(location=tenant_a.location, job_id=job.id)
        failed = services.report_browser_result(
            location=tenant_a.location, job_id=job.id, ok=False, error="mixed content"
        )
        assert failed.status == JobStatus.QUEUED and failed.last_error == "mixed content"
        assert [j.id for j in services.claim_jobs(printer=printer)] == [job.id]

    def test_int04_bridge_printers_refuse_browser_claims_and_finished_jobs_too(
        self, tenant_a
    ) -> None:
        bridge_printer, _ = make_printer(tenant_a, name="Raw")
        job = services.enqueue_test(printer=bridge_printer, actor=tenant_a.user("gm"))
        with pytest.raises(errors.BusinessRuleViolation):
            services.claim_for_browser(location=tenant_a.location, job_id=job.id)
        printer, _ = self.epson(tenant_a, name="Epson")
        done = services.enqueue_test(printer=printer, actor=tenant_a.user("gm"))
        services.claim_for_browser(location=tenant_a.location, job_id=done.id)
        services.report_browser_result(location=tenant_a.location, job_id=done.id, ok=True)
        with pytest.raises(errors.InvalidTransition):
            services.claim_for_browser(location=tenant_a.location, job_id=done.id)

    def test_int04_browser_api_returns_bytes_and_checks_permission_and_tenant(
        self, tenant_a, tenant_b, client_for
    ) -> None:
        import base64

        printer, _ = self.epson(tenant_a)
        job = services.enqueue_test(printer=printer, actor=tenant_a.user("gm"))
        claim = url(tenant_a, f"jobs/{job.id}/browser-claim")
        assert client_for(tenant_a.user("host")).post(claim).status_code == 403
        assert client_for(tenant_b.user("gm")).post(claim).status_code in (403, 404)
        r = client_for(tenant_a.user("cashier")).post(claim)
        assert r.status_code == 200, r.content
        body = r.json()
        assert body["driver"] == "epson_epos" and body["host"] == "192.168.1.50"
        assert base64.b64decode(body["escpos_b64"]) == bytes(job.data)
        result = url(tenant_a, f"jobs/{job.id}/browser-result")
        other = client_for(tenant_b.user("gm")).post(result, {"ok": True}, format="json")
        assert other.status_code in (403, 404)
        r = client_for(tenant_a.user("cashier")).post(result, {"ok": True}, format="json")
        assert r.status_code == 200 and r.json()["status"] == "done"

    def test_int04_printer_api_exposes_and_updates_driver_fields(
        self, tenant_a, client_for
    ) -> None:
        gm = client_for(tenant_a.user("gm"))
        body = {
            "name": "Epson",
            "kind": "receipt",
            "driver": "epson_epos",
            "host": "192.168.1.50",
            "use_https": True,
        }
        r = gm.post(url(tenant_a, "printers"), body, format="json")
        assert r.status_code == 201, r.content
        assert (r.json()["driver"], r.json()["host"], r.json()["use_https"]) == (
            "epson_epos",
            "192.168.1.50",
            True,
        )
        bad = gm.post(
            url(tenant_a, "printers"),
            {"name": "x", "kind": "receipt", "driver": "star_webprnt"},
            format="json",
        )
        assert bad.status_code == 400
        patched = gm.patch(
            url(tenant_a, f"printers/{r.json()['id']}"), {"driver": "bridge"}, format="json"
        )
        assert patched.status_code == 200 and patched.json()["driver"] == "bridge"


# --- POS-07: kitchen chits print by themselves when no KDS screen is online ----------------------


class TestOfflineKitchenFallback:
    def send(self, tenant: Any, menu: Any, capture: Any) -> None:
        server = tenant.user("server")
        with capture(execute=True):
            check = orders.open_check(location=tenant.location, actor=server, table_label="7")
            check = orders.add_items(check=check, items=[{"item_id": menu.fries.id}], actor=server)
            orders.send_items(check=check, actor=server)

    def kds_screen(self, tenant: Any, *, seen_ago: timedelta) -> None:
        from apps.tenancy import services as tenancy
        from apps.tenancy.models import Device

        issued = tenancy.issue_device_code(location=tenant.location, kind="kds", actor=None)
        registered = tenancy.register_device(code=issued.code, name="Fry screen")
        Device.objects.filter(pk=registered.device.pk).update(
            last_seen_at=timezone.now() - seen_ago
        )

    def test_pos07_chit_prints_when_no_kds_screen_is_online(
        self, tenant_a, menu, django_capture_on_commit_callbacks
    ) -> None:
        make_stations(tenant_a, expo=False)
        printer, _ = make_printer(tenant_a, name="Pass", kind="kitchen")
        self.send(tenant_a, menu, django_capture_on_commit_callbacks)
        jobs = PrintJob.objects.filter(printer=printer, kind="chit")
        assert jobs.count() == 1
        assert "Fries" in text_of(jobs.get())

    def test_pos07_no_chit_while_a_kds_screen_is_online(
        self, tenant_a, menu, django_capture_on_commit_callbacks
    ) -> None:
        make_stations(tenant_a, expo=False)
        make_printer(tenant_a, name="Pass", kind="kitchen")
        self.kds_screen(tenant_a, seen_ago=timedelta(seconds=20))
        self.send(tenant_a, menu, django_capture_on_commit_callbacks)
        assert not PrintJob.objects.filter(kind="chit").exists()

    def test_pos07_chit_prints_once_the_kds_screen_goes_quiet(
        self, tenant_a, menu, django_capture_on_commit_callbacks
    ) -> None:
        make_stations(tenant_a, expo=False)
        make_printer(tenant_a, name="Pass", kind="kitchen")
        self.kds_screen(tenant_a, seen_ago=timedelta(minutes=10))
        self.send(tenant_a, menu, django_capture_on_commit_callbacks)
        assert PrintJob.objects.filter(kind="chit").count() == 1

    def test_pos07_no_printer_means_no_chit_and_no_error(
        self, tenant_a, menu, django_capture_on_commit_callbacks
    ) -> None:
        make_stations(tenant_a, expo=False)
        self.send(tenant_a, menu, django_capture_on_commit_callbacks)
        assert not PrintJob.objects.exists()
        assert Ticket.objects.count() == 1

    def test_pos07_another_locations_screen_does_not_count(
        self, tenant_a, tenant_b, menu, django_capture_on_commit_callbacks
    ) -> None:
        make_stations(tenant_a, expo=False)
        make_printer(tenant_a, name="Pass", kind="kitchen")
        self.kds_screen(tenant_b, seen_ago=timedelta(seconds=5))
        self.send(tenant_a, menu, django_capture_on_commit_callbacks)
        assert PrintJob.objects.filter(kind="chit").count() == 1
