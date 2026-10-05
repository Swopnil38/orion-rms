"""INT-07: Uber Eats / DoorDash order injection, mapping, status and menu/86 sync."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from django.db import connection as db_connection
from django.utils import timezone
from freezegun import freeze_time

from apps.core import errors
from apps.integrations import registry, signing
from apps.integrations.models import WebhookEvent
from apps.menu import services as menu_services
from apps.menu.tests.factories import make_menu, option
from apps.notifications.models import Notification
from apps.orders.models import Check
from apps.partners import selectors, services
from apps.partners.models import (
    DeliveryOrder,
    DeliveryStatus,
    ExternalMapping,
    JobStatus,
    OutboundJob,
    PartnerConnection,
)

from .factories import SECRET, connect, order_event, signed, webhook_path

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _reset_fakes():
    for p in ("ubereats", "doordash"):
        registry.fake_delivery(p).reset()


def url(tenant, path: str) -> str:
    return f"/api/v1/locations/{tenant.location.id}/partners/{path}"


def map_item(conn: PartnerConnection, external_id: str, item) -> None:
    mapping = ExternalMapping.objects.get(connection=conn, kind="item", external_id=external_id)
    services.set_mapping(
        location=conn.location, mapping=mapping, item_id=item.id, option_id=None, actor=None
    )


class TestInbound:
    def test_int07_unmapped_item_is_flagged_not_dropped(self, tenant_a, api) -> None:
        make_menu(tenant_a)
        conn = connect(tenant_a)
        r = signed(api, "POST", webhook_path(conn), order_event())
        assert r.status_code == 200, r.content
        order = DeliveryOrder.objects.get()
        assert order.status == DeliveryStatus.NEEDS_MAPPING
        assert "Cola" in order.problem
        assert not Check.objects.exists()  # never half-injected
        unmapped = selectors.mappings(conn, unmapped_only=True)
        assert [m.external_id for m in unmapped] == ["ext-soda"]
        assert Notification.objects.filter(kind="partners.needs_mapping").exists()

    def test_int07_mapping_then_manual_accept_injects_delivery_check(
        self, tenant_a, api, client_for, django_capture_on_commit_callbacks
    ) -> None:
        menu = make_menu(tenant_a)
        conn = connect(tenant_a)
        signed(api, "POST", webhook_path(conn), order_event(total=1))  # provider total ignored
        gm = client_for(tenant_a.user("shift_manager"))
        mapping = ExternalMapping.objects.get(connection=conn, external_id="ext-soda")
        r = gm.patch(
            url(tenant_a, f"mappings/{mapping.id}"), {"item_id": str(menu.soda.id)}, format="json"
        )
        assert r.status_code == 200, r.content
        assert r.json()["is_mapped"] is True
        order = DeliveryOrder.objects.get()
        assert order.status == DeliveryStatus.PENDING_ACCEPT  # mapped orders move on by themselves
        with django_capture_on_commit_callbacks(execute=True):
            r = gm.post(
                url(tenant_a, f"delivery-orders/{order.id}/actions"),
                {"action": "accept"},
                format="json",
                HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
            )
        assert r.status_code == 200, r.content
        body = r.json()
        assert body["status"] == "accepted"
        check = Check.objects.get()
        assert (check.source, check.mode, check.external_ref) == (
            "delivery",
            "counter",
            order.external_id,
        )
        assert body["check_total"]["amount"] == check.total != 1  # priced by us, not the provider
        assert check.total == 653  # 600 + 8.75% tax, rounded half up
        sent = registry.fake_delivery("ubereats").statuses
        assert [(u.external_order_id, u.status) for _, u in sent] == [
            (order.external_id, "accepted")
        ]

    def test_int07_auto_accept_setting_injects_and_accepts(
        self, tenant_a, api, django_capture_on_commit_callbacks
    ) -> None:
        menu = make_menu(tenant_a)
        conn = connect(tenant_a, auto_accept=True)
        # items mapped up front (as after a menu sync)
        event = order_event()
        with django_capture_on_commit_callbacks(execute=True):
            signed(api, "POST", webhook_path(conn), event)
        map_item(conn, "ext-soda", menu.soda)  # unblocks and auto-accepts
        with django_capture_on_commit_callbacks(execute=True):
            services.reevaluate_waiting(connection=conn)
        order = DeliveryOrder.objects.get()
        assert order.status == DeliveryStatus.ACCEPTED
        assert Check.objects.get().source == "delivery"
        # a second order, already mapped, is accepted straight away
        with django_capture_on_commit_callbacks(execute=True):
            signed(api, "POST", webhook_path(conn), order_event())
        assert DeliveryOrder.objects.filter(status=DeliveryStatus.ACCEPTED).count() == 2
        assert Check.objects.count() == 2

    def test_int07_modifier_mapping_and_priced_by_menu(self, tenant_a, api) -> None:
        menu = make_menu(tenant_a)
        conn = connect(tenant_a)
        lines = [
            {
                "id": "ext-burger",
                "name": "Burger",
                "quantity": 1,
                "modifiers": [
                    {"id": "m-mr", "name": "Medium rare"},
                    {"id": "m-bacon", "name": "Bacon"},
                ],
            }
        ]
        signed(api, "POST", webhook_path(conn), order_event(lines=lines))
        assert ExternalMapping.objects.filter(connection=conn, kind="option").count() == 2
        order = DeliveryOrder.objects.get()
        assert order.status == DeliveryStatus.NEEDS_MAPPING
        map_item(conn, "ext-burger", menu.burger)
        for ext, opt in (
            ("m-mr", option(menu.temp, "Medium rare")),
            ("m-bacon", option(menu.extras, "Bacon")),
        ):
            m = ExternalMapping.objects.get(connection=conn, kind="option", external_id=ext)
            services.set_mapping(
                location=conn.location, mapping=m, item_id=None, option_id=opt.id, actor=None
            )
        order.refresh_from_db()
        services.accept_order(order=order, actor=tenant_a.user("gm"))
        order.refresh_from_db()
        assert order.status == DeliveryStatus.ACCEPTED, order.problem
        item = order.check_ref.items.get()
        assert item.modifiers_total == 250

    def test_int07_item_86d_fails_visibly_and_can_be_retried(self, tenant_a, api) -> None:
        menu = make_menu(tenant_a)
        conn = connect(tenant_a)
        signed(api, "POST", webhook_path(conn), order_event())
        map_item(conn, "ext-soda", menu.soda)
        menu_services.set_86(item=menu.soda, location=tenant_a.location, is_86d=True)
        order = DeliveryOrder.objects.get()
        gm = tenant_a.user("gm")
        order = services.accept_order(order=order, actor=gm)
        assert order.status == DeliveryStatus.FAILED
        assert "86" in order.problem
        assert not Check.objects.exists()
        menu_services.set_86(item=menu.soda, location=tenant_a.location, is_86d=False)
        order = services.accept_order(order=order, actor=gm)
        assert order.status == DeliveryStatus.ACCEPTED
        assert Check.objects.count() == 1

    def test_int07_accept_is_replay_safe(self, tenant_a, api) -> None:
        menu = make_menu(tenant_a)
        conn = connect(tenant_a)
        signed(api, "POST", webhook_path(conn), order_event())
        map_item(conn, "ext-soda", menu.soda)
        order = DeliveryOrder.objects.get()
        gm = tenant_a.user("gm")
        services.accept_order(order=order, actor=gm)
        services.accept_order(order=order, actor=gm)
        assert Check.objects.count() == 1
        assert OutboundJob.objects.filter(kind="status").count() == 1

    def test_int07_reject_tells_provider(
        self, tenant_a, api, django_capture_on_commit_callbacks
    ) -> None:
        make_menu(tenant_a)
        conn = connect(tenant_a)
        signed(api, "POST", webhook_path(conn), order_event())
        order = DeliveryOrder.objects.get()
        with django_capture_on_commit_callbacks(execute=True):
            services.reject_order(order=order, actor=tenant_a.user("gm"), reason="Kitchen closed")
        order.refresh_from_db()
        assert order.status == DeliveryStatus.REJECTED
        ((_, update),) = registry.fake_delivery("ubereats").statuses
        assert (update.status, update.reason) == ("denied", "Kitchen closed")

    def test_int07_status_updates_back_to_provider(
        self, tenant_a, api, django_capture_on_commit_callbacks
    ) -> None:
        menu = make_menu(tenant_a)
        conn = connect(tenant_a)
        signed(api, "POST", webhook_path(conn), order_event())
        map_item(conn, "ext-soda", menu.soda)
        order = DeliveryOrder.objects.get()
        with django_capture_on_commit_callbacks(execute=True):
            services.accept_order(order=order, actor=tenant_a.user("gm"))
            services.set_order_status(order=order, status="ready", actor=tenant_a.user("gm"))
            services.set_order_status(order=order, status="picked_up", actor=tenant_a.user("gm"))
        seen = [u.status for _, u in registry.fake_delivery("ubereats").statuses]
        assert seen == ["accepted", "ready", "picked_up"]
        with pytest.raises(errors.InvalidTransition):
            services.set_order_status(order=order, status="ready", actor=tenant_a.user("gm"))

    def test_int07_check_closed_completes_order(self, tenant_a, api) -> None:
        menu = make_menu(tenant_a)
        conn = connect(tenant_a)
        signed(api, "POST", webhook_path(conn), order_event())
        map_item(conn, "ext-soda", menu.soda)
        order = services.accept_order(order=DeliveryOrder.objects.get(), actor=tenant_a.user("gm"))
        services.on_check_closed(check_id=order.check_ref_id)
        order.refresh_from_db()
        assert order.status == DeliveryStatus.COMPLETED

    def test_int07_provider_cancel_flags_for_manager(self, tenant_a, api) -> None:
        menu = make_menu(tenant_a)
        conn = connect(tenant_a)
        ev = order_event()
        signed(api, "POST", webhook_path(conn), ev)
        map_item(conn, "ext-soda", menu.soda)
        services.accept_order(order=DeliveryOrder.objects.get(), actor=tenant_a.user("gm"))
        cancel = order_event(order_id=ev["order"]["id"], kind="order.canceled")
        assert signed(api, "POST", webhook_path(conn), cancel).status_code == 200
        order = DeliveryOrder.objects.get()
        assert order.status == DeliveryStatus.CANCELED
        assert "Void check" in order.problem
        assert Check.objects.get().status == "open"  # never auto-voided
        assert Notification.objects.filter(kind="partners.order_canceled").exists()

    def test_int07_malformed_and_float_money_rejected(self, tenant_a, api) -> None:
        conn = connect(tenant_a)
        bad = order_event(total=19.99)  # type: ignore[arg-type]
        assert signed(api, "POST", webhook_path(conn), bad).status_code == 400
        assert signed(api, "POST", webhook_path(conn), order_event(lines=[])).status_code == 400
        assert not DeliveryOrder.objects.exists()

    def test_int07_currency_mismatch_is_refused_visibly(self, tenant_a, api) -> None:
        conn = connect(tenant_a)
        signed(api, "POST", webhook_path(conn), order_event(currency="EUR"))
        order = DeliveryOrder.objects.get()
        assert order.status == DeliveryStatus.FAILED
        with pytest.raises(errors.BusinessRuleViolation):
            services.accept_order(order=order, actor=tenant_a.user("gm"))


class TestSignatures:
    def test_int07_forged_signature_rejected(self, tenant_a, api) -> None:
        conn = connect(tenant_a)
        r = signed(api, "POST", webhook_path(conn), order_event(), secret="not-the-secret")
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "invalid_signature"
        assert not DeliveryOrder.objects.exists()
        assert not WebhookEvent.objects.exists()

    def test_int07_missing_tampered_and_stale_signatures_rejected(self, tenant_a, api) -> None:
        conn = connect(tenant_a)
        path = webhook_path(conn)
        body = b'{"event_id": "e1", "type": "order.created"}'
        assert api.post(path, data=body, content_type="application/json").status_code == 401
        header = signing.sign(SECRET, method="POST", path=path, body=body, nonce="n1")
        tampered = api.post(
            path, data=body + b" ", content_type="application/json", HTTP_X_ORION_SIGNATURE=header
        )
        assert tampered.status_code == 401
        old = int(timezone.now().timestamp()) - 3600
        stale = signed(api, "POST", path, order_event(), timestamp=old)
        assert stale.status_code == 401

    def test_int07_signature_is_bound_to_the_path(self, tenant_a, api) -> None:
        conn = connect(tenant_a)
        other = connect(tenant_a, "doordash")
        # a request signed for one store's URL cannot be sent to another's, even with the secret
        header_for_other = signing.sign(
            SECRET, method="POST", path=webhook_path(other), body=b"{}", nonce="n"
        )
        r = api.post(
            webhook_path(conn),
            data=b"{}",
            content_type="application/json",
            HTTP_X_ORION_SIGNATURE=header_for_other,
        )
        assert r.status_code == 401

    def test_int07_unknown_disabled_store_and_provider_look_the_same(self, tenant_a, api) -> None:
        conn = connect(tenant_a)
        good = signed(api, "POST", webhook_path(conn) + "x", order_event())
        unknown_provider = signed(
            api, "POST", "/api/v1/webhooks/delivery/grubhub/s1", order_event()
        )
        services.update_connection(connection=conn, data={"enabled": False})
        disabled = signed(api, "POST", webhook_path(conn), order_event())
        assert good.status_code == unknown_provider.status_code == disabled.status_code == 401
        assert (
            good.json()["error"]["code"]
            == unknown_provider.json()["error"]["code"]
            == "invalid_signature"
        )
        assert good.json()["error"]["message"] == disabled.json()["error"]["message"]

    def test_int07_replayed_event_is_processed_once(self, tenant_a, api) -> None:
        menu = make_menu(tenant_a)
        conn = connect(tenant_a, auto_accept=True)
        signed(api, "POST", webhook_path(conn), order_event())
        map_item(conn, "ext-soda", menu.soda)
        ev = order_event()
        first = signed(api, "POST", webhook_path(conn), ev)
        replay = signed(api, "POST", webhook_path(conn), ev)  # fresh signature, same event id
        assert first.json() == {"received": True, "duplicate": False}
        assert replay.json() == {"received": True, "duplicate": True}
        assert DeliveryOrder.objects.count() == 2
        assert Check.objects.count() == 2  # one per order; the replay added nothing
        assert WebhookEvent.objects.filter(event_id__endswith=ev["event_id"]).count() == 1

    def test_int07_same_order_new_event_id_does_not_duplicate(self, tenant_a, api) -> None:
        conn = connect(tenant_a)
        a = order_event(order_id="ord-1")
        b = order_event(order_id="ord-1")
        signed(api, "POST", webhook_path(conn), a)
        signed(api, "POST", webhook_path(conn), b)
        assert DeliveryOrder.objects.count() == 1

    def test_int07_failed_processing_is_retried_by_provider_redelivery(
        self, tenant_a, api, monkeypatch
    ) -> None:
        conn = connect(tenant_a)
        ev = order_event()
        real = services.ingest_order

        def boom(**kwargs):
            raise RuntimeError("db hiccup")

        monkeypatch.setattr(services, "ingest_order", boom)
        api.raise_request_exception = False
        assert signed(api, "POST", webhook_path(conn), ev).status_code == 500
        row = WebhookEvent.objects.get()
        assert row.processed_at is None and "db hiccup" in row.error
        monkeypatch.setattr(services, "ingest_order", real)
        assert signed(api, "POST", webhook_path(conn), ev).json()["duplicate"] is False
        assert DeliveryOrder.objects.count() == 1


class TestCrossTenant:
    def test_int07_other_tenants_secret_cannot_post_to_my_store(
        self, tenant_a, tenant_b, api
    ) -> None:
        conn_a = connect(tenant_a, secret="secret-a")
        connect(tenant_b, secret="secret-b")
        r = signed(api, "POST", webhook_path(conn_a), order_event(), secret="secret-b")
        assert r.status_code == 401
        assert not DeliveryOrder.objects.exists()

    def test_int07_store_id_cannot_be_claimed_twice(self, tenant_a, tenant_b) -> None:
        connect(tenant_a, store_id="shared-store")
        with pytest.raises(errors.Conflict):
            connect(tenant_b, store_id="shared-store")

    def test_int07_event_ids_are_namespaced_per_connection(self, tenant_a, tenant_b, api) -> None:
        conn_a = connect(tenant_a, secret="secret-a")
        conn_b = connect(tenant_b, secret="secret-b")
        ev = order_event(event_id="evt-same")
        a = signed(api, "POST", webhook_path(conn_a), ev, secret="secret-a")
        b = signed(
            api, "POST", webhook_path(conn_b), order_event(event_id="evt-same"), secret="secret-b"
        )
        assert a.json()["duplicate"] is False and b.json()["duplicate"] is False
        assert DeliveryOrder.objects.filter(organization_id=tenant_a.org.id).count() == 1
        assert DeliveryOrder.objects.filter(organization_id=tenant_b.org.id).count() == 1

    def test_int07_manager_api_is_tenant_isolated(
        self, tenant_a, tenant_b, api, client_for
    ) -> None:
        menu_b = make_menu(tenant_b)
        conn_a = connect(tenant_a)
        signed(api, "POST", webhook_path(conn_a), order_event())
        order = DeliveryOrder.objects.get()
        mapping = ExternalMapping.objects.get()
        owner_b = client_for(tenant_b.user("owner"))
        # tenant B cannot reach A's location at all
        assert owner_b.get(url(tenant_a, f"delivery-orders/{order.id}")).status_code == 404
        # nor A's order through B's own location
        assert owner_b.get(url(tenant_b, f"delivery-orders/{order.id}")).status_code == 404
        assert (
            owner_b.patch(url(tenant_b, f"mappings/{mapping.id}"), {}, format="json").status_code
            == 404
        )
        # A's mapping cannot point at B's menu item
        gm_a = client_for(tenant_a.user("gm"))
        r = gm_a.patch(
            url(tenant_a, f"mappings/{mapping.id}"), {"item_id": str(menu_b.soda.id)}, format="json"
        )
        assert r.status_code == 404
        assert owner_b.get(url(tenant_b, "delivery-orders")).json() == []


class TestFailureQueue:
    def test_int07_failed_status_update_is_retried_with_backoff(
        self, tenant_a, api, django_capture_on_commit_callbacks
    ) -> None:
        menu = make_menu(tenant_a)
        conn = connect(tenant_a)
        signed(api, "POST", webhook_path(conn), order_event())
        map_item(conn, "ext-soda", menu.soda)
        fake = registry.fake_delivery("ubereats")
        fake.fail_next = 2
        t0 = timezone.now()
        with freeze_time(t0), django_capture_on_commit_callbacks(execute=True):
            services.accept_order(order=DeliveryOrder.objects.get(), actor=tenant_a.user("gm"))
        job = OutboundJob.objects.get()
        assert (job.status, job.attempts) == (JobStatus.PENDING, 1)
        assert "ProviderError" in job.last_error
        assert job.next_attempt_at == t0 + timedelta(seconds=30)
        assert services.process_due_jobs(now=t0 + timedelta(seconds=10)) == 0  # not due yet
        assert services.process_due_jobs(now=t0 + timedelta(seconds=31)) == 0  # fails again
        job.refresh_from_db()
        assert job.attempts == 2
        assert job.next_attempt_at == t0 + timedelta(seconds=31 + 60)
        assert services.process_due_jobs(now=t0 + timedelta(minutes=5)) == 1
        job.refresh_from_db()
        assert job.status == JobStatus.DONE
        assert len(fake.statuses) == 1  # delivered exactly once

    def test_int07_job_dies_after_max_attempts_and_can_be_retried(
        self, tenant_a, api, client_for, django_capture_on_commit_callbacks
    ) -> None:
        make_menu(tenant_a)
        conn = connect(tenant_a)
        signed(api, "POST", webhook_path(conn), order_event())
        fake = registry.fake_delivery("ubereats")
        fake.fail_next = 100
        with django_capture_on_commit_callbacks(execute=True):
            services.reject_order(order=DeliveryOrder.objects.get(), actor=None, reason="x")
        now = timezone.now()
        for _ in range(services.MAX_ATTEMPTS + 2):
            now += timedelta(hours=2)
            services.process_due_jobs(now=now)
        job = OutboundJob.objects.get()
        assert (job.status, job.attempts) == (JobStatus.DEAD, services.MAX_ATTEMPTS)
        assert Notification.objects.filter(kind="partners.job_dead").exists()
        gm = client_for(tenant_a.user("gm"))
        listed = gm.get(url(tenant_a, "jobs?status=dead")).json()
        assert [j["id"] for j in listed] == [str(job.id)]
        fake.fail_next = 0
        with django_capture_on_commit_callbacks(execute=True):
            r = gm.post(url(tenant_a, f"jobs/{job.id}/retry"))
        assert r.status_code == 200, r.content
        job.refresh_from_db()
        assert job.status == JobStatus.DONE
        assert gm.post(url(tenant_a, f"jobs/{job.id}/retry")).status_code == 409


class TestMenuSync:
    def test_int07_menu_sync_pushes_menu_and_maps_ids(
        self, tenant_a, client_for, django_capture_on_commit_callbacks
    ) -> None:
        menu = make_menu(tenant_a)
        conn = connect(tenant_a)
        gm = client_for(tenant_a.user("gm"))
        with django_capture_on_commit_callbacks(execute=True):
            r = gm.post(url(tenant_a, f"connections/{conn.id}/sync"))
        assert r.status_code == 202, r.content
        ((store, items),) = registry.fake_delivery("ubereats").menus
        assert store == conn.store_id
        by_name = {i.name: i for i in items}
        assert by_name["Burger"].price == 1650 and by_name["Burger"].available
        assert by_name["Burger"].category == "Mains"
        conn.refresh_from_db()
        assert conn.last_menu_sync_at is not None
        # our ids are now the provider's ids and map to the menu
        assert (
            ExternalMapping.objects.get(connection=conn, external_id=str(menu.burger.id)).item_id
            == menu.burger.id
        )

    def test_int07_eighty_six_is_pushed_to_provider(
        self, tenant_a, django_capture_on_commit_callbacks
    ) -> None:
        menu = make_menu(tenant_a)
        conn = connect(tenant_a)
        doordash = connect(tenant_a, "doordash")
        with django_capture_on_commit_callbacks(execute=True):
            services.sync_menu(connection=conn)
        with django_capture_on_commit_callbacks(execute=True):
            menu_services.set_86(item=menu.soda, location=tenant_a.location, is_86d=True)
        with django_capture_on_commit_callbacks(execute=True):
            menu_services.set_86(item=menu.soda, location=tenant_a.location, is_86d=False)
        fake = registry.fake_delivery("ubereats")
        assert fake.availability == [
            (conn.store_id, str(menu.soda.id), False),
            (conn.store_id, str(menu.soda.id), True),
        ]
        assert registry.fake_delivery("doordash").availability == []  # never synced: no mapping
        assert doordash.id != conn.id

    def test_int07_sync_requires_enabled_delivery_connection(self, tenant_a) -> None:
        conn = connect(tenant_a)
        services.update_connection(connection=conn, data={"enabled": False})
        conn.refresh_from_db()
        with pytest.raises(errors.BusinessRuleViolation):
            services.sync_menu(connection=conn)


class TestConnections:
    def test_int07_credentials_are_encrypted_and_never_returned(self, tenant_a, client_for) -> None:
        gm = client_for(tenant_a.user("gm"))
        r = gm.post(
            url(tenant_a, "connections"),
            {
                "provider": "ubereats",
                "store_id": "st-1",
                "credentials": {"webhook_secret": "very-secret-value", "client_secret": "csec-1"},
                "auto_accept": True,
                "enabled": True,
            },
            format="json",
        )
        assert r.status_code == 201, r.content
        body = r.json()
        assert body["has_credentials"] is True and body["auto_accept"] is True
        assert "very-secret-value" not in r.content.decode()
        assert "credentials" not in body
        with db_connection.cursor() as cur:
            cur.execute("select credentials_enc from partners_partnerconnection")
            raw = bytes(cur.fetchone()[0])
        assert b"very-secret-value" not in raw and raw
        assert (
            services.credentials_for(PartnerConnection.objects.get()).webhook_secret
            == "very-secret-value"
        )
        listed = gm.get(url(tenant_a, "connections")).json()
        assert "very-secret-value" not in str(listed)

    def test_int07_cannot_enable_without_secret_or_duplicate_provider(
        self, tenant_a, client_for
    ) -> None:
        gm = client_for(tenant_a.user("gm"))
        r = gm.post(
            url(tenant_a, "connections"), {"provider": "doordash", "store_id": "s"}, format="json"
        )
        assert r.status_code == 201
        cid = r.json()["id"]
        assert (
            gm.patch(
                url(tenant_a, f"connections/{cid}"), {"enabled": True}, format="json"
            ).status_code
            == 400
        )
        r = gm.patch(
            url(tenant_a, f"connections/{cid}"),
            {"enabled": True, "credentials": {"webhook_secret": "w"}},
            format="json",
        )
        assert r.status_code == 200 and r.json()["enabled"] is True
        dup = gm.post(
            url(tenant_a, "connections"), {"provider": "doordash", "store_id": "s2"}, format="json"
        )
        assert dup.status_code == 409

    def test_int07_permissions(self, tenant_a, api, client_for) -> None:
        menu = make_menu(tenant_a)
        conn = connect(tenant_a)
        signed(api, "POST", webhook_path(conn), order_event())
        map_item(conn, "ext-soda", menu.soda)
        order = DeliveryOrder.objects.get()
        body = {"provider": "doordash", "store_id": "z"}
        # configuring is owner/gm only
        assert (
            client_for(tenant_a.user("shift_manager"))
            .post(url(tenant_a, "connections"), body, format="json")
            .status_code
            == 403
        )
        assert (
            client_for(tenant_a.user("server")).get(url(tenant_a, "connections")).status_code == 403
        )
        assert (
            client_for(tenant_a.user("host")).get(url(tenant_a, "delivery-orders")).status_code
            == 403
        )
        # operating (accept, map) is open to shift managers; servers cannot
        action = url(tenant_a, f"delivery-orders/{order.id}/actions")
        key = {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}
        assert (
            client_for(tenant_a.user("server"))
            .post(action, {"action": "accept"}, format="json", **key)
            .status_code
            == 403
        )
        r = client_for(tenant_a.user("shift_manager")).post(
            action, {"action": "accept"}, format="json", **key
        )
        assert r.status_code == 200 and r.json()["status"] == "accepted"
        assert (
            client_for(tenant_a.user("shift_manager"))
            .get(url(tenant_a, "delivery-orders"))
            .status_code
            == 200
        )
        # replayed request with the same idempotency key returns the same answer
        again = client_for(tenant_a.user("shift_manager")).post(
            action, {"action": "accept"}, format="json", **key
        )
        assert again.status_code == 200
        assert Check.objects.count() == 1
