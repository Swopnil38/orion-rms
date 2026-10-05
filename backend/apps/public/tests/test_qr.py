"""FOH-06 QR table ordering and pay: public menu, guest cart, confirmation, paying, receipts."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone
from freezegun import freeze_time

from apps.floor.models import Table
from apps.floor.tests.factories import make_floor
from apps.guests.models import Guest
from apps.integrations import registry
from apps.menu.tests.factories import make_menu, option
from apps.orders import selectors as orders_selectors
from apps.orders.models import Check
from apps.payments import selectors as payment_selectors
from apps.payments import services as payments
from apps.public import services
from apps.public.models import GuestOrder, GuestOrderStatus

from .factories import public_setup, seat, table_token

pytestmark = pytest.mark.django_db

SLUG = "alpha-eats"


@pytest.fixture(autouse=True)
def _clean_outboxes():
    registry.fake_sms().outbox.clear()
    mail.outbox.clear()


@pytest.fixture
def venue(tenant_a):
    _, tables = make_floor(tenant_a)
    menu = make_menu(tenant_a)
    config = public_setup(tenant_a, SLUG)
    return type("Venue", (), {"tables": tables, "menu": menu, "config": config})


def key() -> dict[str, str]:
    return {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}


def t_url(token: str, path: str = "") -> str:
    return f"/api/v1/public/tables/{token}" + (f"/{path}" if path else "")


def cart(*items, client_id=None, **extra):
    return {
        "client_id": str(client_id or uuid.uuid4()),
        "items": [
            {"item_id": str(i.id), "quantity": 1} if not isinstance(i, dict) else i for i in items
        ],
        **extra,
    }


def order(api, token, body):
    return api.post(t_url(token, "orders"), body, format="json", **key())


def check_of(tenant, table) -> Check:
    seating = Table.objects.get(pk=table.pk).seatings.exclude(status="closed").first()
    return Check.objects.get(seating_id=seating.id)


class TestMenu:
    def test_foh06_menu_hides_internal_fields_and_filters_allergens(
        self, api, tenant_a, venue
    ) -> None:
        token = table_token(tenant_a, venue.tables["1"])
        full = api.get(t_url(token, "menu"))
        assert full.status_code == 200
        names = {i["name"] for i in full.json()["items"]}
        assert {"Burger", "Fries", "Soda"} <= names
        item = next(i for i in full.json()["items"] if i["name"] == "Burger")
        assert set(item) == {
            "id",
            "category_id",
            "name",
            "description",
            "price",
            "available",
            "allergens",
            "dietary_tags",
            "image_url",
            "modifier_group_ids",
        }  # no station, course, tax or cost
        assert item["price"] == {"amount": 1650, "currency": "USD"}
        filtered = api.get(t_url(token, "menu") + "?allergens=gluten")
        assert "Burger" not in {i["name"] for i in filtered.json()["items"]}
        assert "Fries" in {i["name"] for i in filtered.json()["items"]}
        assert api.get(t_url(token, "menu") + "?allergens=kryptonite").status_code == 400
        assert api.get(t_url(token, "menu") + "?dietary=vegan").json()["items"] == []

    def test_foh06_86d_item_is_shown_unavailable_and_cannot_be_ordered(
        self, api, tenant_a, venue
    ) -> None:
        from apps.menu import services as menu_services

        menu_services.set_86(item=venue.menu.fries, location=tenant_a.location, is_86d=True)
        seat(tenant_a, venue.tables["1"])
        token = table_token(tenant_a, venue.tables["1"])
        items = api.get(t_url(token, "menu")).json()["items"]
        assert next(i for i in items if i["name"] == "Fries")["available"] is False
        r = order(api, token, cart(venue.menu.fries))
        assert r.status_code == 409 and r.json()["error"]["code"] == "item_86d"
        assert GuestOrder.objects.count() == 0

    def test_foh06_location_menu_by_slug(self, api, venue) -> None:
        r = api.get(f"/api/v1/public/locations/{SLUG}/menu")
        assert r.status_code == 200 and r.json()["items"]


class TestOrdering:
    def test_foh06_order_needs_a_seated_table(self, api, tenant_a, venue) -> None:
        token = table_token(tenant_a, venue.tables["1"])
        r = order(api, token, cart(venue.menu.fries))
        assert r.status_code == 409 and r.json()["error"]["code"] == "table_not_ready"
        assert Check.objects.count() == 0

    def test_foh06_order_waits_for_server_confirmation_then_sends(
        self, api, tenant_a, venue, client_for
    ) -> None:
        seat(tenant_a, venue.tables["1"])
        token = table_token(tenant_a, venue.tables["1"])
        burger = {
            "item_id": str(venue.menu.burger.id),
            "quantity": 2,
            "modifiers": [{"option_id": str(option(venue.menu.temp, "Medium rare").id)}],
            "allergy": "peanut",
        }
        r = order(api, token, cart(burger, venue.menu.fries, note="Table by window"))
        assert r.status_code == 201, r.content
        assert r.json()["status"] == "pending"
        check = check_of(tenant_a, venue.tables["1"])
        assert check.server_id == tenant_a.user("server").id  # opened on the seating's server
        lines = list(check.items.order_by("sort_order"))
        assert [(i.name, i.quantity, i.status, i.source) for i in lines] == [
            ("Burger", 2, "unsent", "guest"),
            ("Fries", 1, "unsent", "guest"),
        ]
        assert lines[0].allergy == "peanut"
        # Server-side price and totals, not the client's.
        assert int(lines[0].unit_price) == 1650 and int(check.subtotal) == 2 * 1650 + 595

        server = client_for(tenant_a.user("server"))
        loc = f"/api/v1/locations/{tenant_a.location.id}"
        pending = server.get(f"{loc}/guest-orders?status=pending").json()
        assert len(pending) == 1 and pending[0]["table_name"] == "1"
        assert [i["name"] for i in pending[0]["items"]] == ["Burger", "Fries"]

        done = server.post(f"{loc}/guest-orders/{pending[0]['id']}/confirm", {}, format="json")
        assert done.status_code == 200 and done.json()["status"] == "sent"
        assert {i.status for i in check.items.all()} == {"sent"}
        again = server.post(f"{loc}/guest-orders/{pending[0]['id']}/confirm", {}, format="json")
        assert again.status_code == 200  # replay is a no-op
        status = api.get(t_url(token, f"orders/{r.json()['client_id']}"))
        assert status.json()["status"] == "sent"

    def test_foh06_declined_guest_order_is_removed_from_the_check(
        self, api, tenant_a, venue, client_for
    ) -> None:
        seat(tenant_a, venue.tables["1"])
        token = table_token(tenant_a, venue.tables["1"])
        order(api, token, cart(venue.menu.fries))
        server = client_for(tenant_a.user("server"))
        loc = f"/api/v1/locations/{tenant_a.location.id}"
        guest_order = GuestOrder.objects.get()
        r = server.post(f"{loc}/guest-orders/{guest_order.id}/reject", {}, format="json")
        assert r.status_code == 200 and r.json()["status"] == "rejected"
        check = check_of(tenant_a, venue.tables["1"])
        assert [i.status for i in check.items.all()] == ["removed"] and int(check.total) == 0
        assert (
            server.post(
                f"{loc}/guest-orders/{guest_order.id}/confirm", {}, format="json"
            ).status_code
            == 409
        )

    def test_foh06_auto_send_goes_straight_to_the_kitchen(self, api, tenant_a, venue) -> None:
        services.update_settings(
            location=tenant_a.location, data={"qr_auto_send": True}, actor=tenant_a.user("gm")
        )
        seat(tenant_a, venue.tables["2"])
        token = table_token(tenant_a, venue.tables["2"])
        r = order(api, token, cart(venue.menu.soda))
        assert r.status_code == 201 and r.json()["status"] == "sent"
        check = check_of(tenant_a, venue.tables["2"])
        item = check.items.get()
        assert item.status == "sent" and item.source == "guest" and item.sent_at is not None

    def test_foh06_replaying_the_cart_adds_nothing(self, api, tenant_a, venue) -> None:
        seat(tenant_a, venue.tables["1"])
        token = table_token(tenant_a, venue.tables["1"])
        body = cart(venue.menu.fries)
        first = order(api, token, body)
        second = order(api, token, body)  # same client_id, new Idempotency-Key
        assert first.status_code == second.status_code == 201
        assert first.json()["id"] == second.json()["id"]
        assert check_of(tenant_a, venue.tables["1"]).items.count() == 1
        headers = key()
        extra = cart(venue.menu.soda)
        a = api.post(t_url(token, "orders"), extra, format="json", **headers)
        b = api.post(t_url(token, "orders"), extra, format="json", **headers)
        assert a.status_code == b.status_code == 201 and a.json() == b.json()
        assert check_of(tenant_a, venue.tables["1"]).items.count() == 2

    def test_foh06_order_requires_an_idempotency_key(self, api, tenant_a, venue) -> None:
        seat(tenant_a, venue.tables["1"])
        token = table_token(tenant_a, venue.tables["1"])
        r = api.post(t_url(token, "orders"), cart(venue.menu.fries), format="json")
        assert r.status_code == 400

    def test_foh06_cart_limits_and_unknown_items(self, api, tenant_a, tenant_b, venue) -> None:
        seat(tenant_a, venue.tables["1"])
        token = table_token(tenant_a, venue.tables["1"])
        too_many = cart(*[{"item_id": str(venue.menu.fries.id), "quantity": 1}] * 21)
        assert order(api, token, too_many).status_code == 400
        assert (
            order(
                api, token, cart({"item_id": str(venue.menu.fries.id), "quantity": 99})
            ).status_code
            == 400
        )
        assert order(api, token, {"client_id": str(uuid.uuid4()), "items": []}).status_code == 400
        # An item from another organization is "not on the menu", never priced or added.
        other_menu = make_menu(tenant_b)
        r = order(api, token, cart(other_menu.fries))
        assert r.status_code == 400 and r.json()["error"]["code"] == "item_unavailable"
        r = order(api, token, cart({"item_id": str(uuid.uuid4()), "quantity": 1}))
        assert r.status_code == 400
        assert GuestOrder.objects.count() == 0

    def test_foh06_item_from_a_menu_not_offered_here_is_refused(self, api, tenant_a, venue) -> None:
        from apps.menu import services as menu_services

        menu_services.set_menu_availability(
            menu=venue.menu.menu, location=tenant_a.location, offered=False, windows=[]
        )
        seat(tenant_a, venue.tables["1"])
        token = table_token(tenant_a, venue.tables["1"])
        r = order(api, token, cart(venue.menu.fries))
        assert r.status_code == 400 and r.json()["error"]["code"] == "item_unavailable"

    def test_foh06_second_order_joins_the_same_check(self, api, tenant_a, venue) -> None:
        services.update_settings(
            location=tenant_a.location, data={"qr_auto_send": True}, actor=tenant_a.user("gm")
        )
        seat(tenant_a, venue.tables["1"])
        token = table_token(tenant_a, venue.tables["1"])
        order(api, token, cart(venue.menu.fries))
        order(api, token, cart(venue.menu.soda))
        assert Check.objects.count() == 1
        assert check_of(tenant_a, venue.tables["1"]).items.count() == 2

    def test_foh06_ordering_off_is_not_found(self, api, tenant_a, venue) -> None:
        services.update_settings(
            location=tenant_a.location,
            data={"qr_ordering_enabled": False},
            actor=tenant_a.user("gm"),
        )
        seat(tenant_a, venue.tables["1"])
        token = table_token(tenant_a, venue.tables["1"])
        r = order(api, token, cart(venue.menu.fries))
        assert r.status_code == 404 and r.json()["error"]["code"] == "qr_disabled"

    def test_foh06_seating_without_a_server_cannot_open_a_tab(self, api, tenant_a, venue) -> None:
        seat(tenant_a, venue.tables["1"], server=False)
        token = table_token(tenant_a, venue.tables["1"])
        r = order(api, token, cart(venue.menu.fries))
        assert r.status_code == 409 and r.json()["error"]["code"] == "table_not_ready"


class TestPaying:
    @pytest.fixture
    def seated(self, api, tenant_a, venue):
        services.update_settings(
            location=tenant_a.location, data={"qr_auto_send": True}, actor=tenant_a.user("gm")
        )
        seat(tenant_a, venue.tables["1"])
        token = table_token(tenant_a, venue.tables["1"])
        assert (
            order(
                api,
                token,
                cart(
                    {
                        "item_id": str(venue.menu.burger.id),
                        "quantity": 1,
                        "modifiers": [{"option_id": str(option(venue.menu.temp, "Rare").id)}],
                    },
                    venue.menu.fries,
                ),
            ).status_code
            == 201
        )
        return token

    def pay(self, api, token, **body):
        return api.post(
            t_url(token, "payments"),
            {"client_id": str(uuid.uuid4()), **body},
            format="json",
            **key(),
        )

    def finish(self, api, token, started, *, approve=True):
        registry.fake_gateway().complete_in_browser(
            payment_selectors.get_payment(
                Check.objects.first().location, started["payment_id"]
            ).provider_intent_id,
            approve=approve,
        )
        return api.post(
            t_url(token, f"payments/{started['payment_id']}/confirm"), {}, format="json"
        )

    def test_foh06_check_shows_only_this_tables_lines_and_tip_options(
        self, api, tenant_a, venue, seated
    ) -> None:
        r = api.get(t_url(seated, "check"))
        body = r.json()["check"]
        assert [i["name"] for i in body["items"]] == ["Burger", "Fries"]
        assert body["total"]["amount"] > 0 and body["balance_due"] == body["total"]
        assert [t["percent_bp"] for t in body["tip_options"]] == [1800, 2000, 2200]
        assert body["payable_now"] == body["balance_due"]

    def test_foh06_pay_in_full_with_tip_closes_check_and_gives_receipt(
        self, api, tenant_a, venue, seated, django_capture_on_commit_callbacks
    ) -> None:
        due = api.get(t_url(seated, "check")).json()["check"]["balance_due"]["amount"]
        r = self.pay(api, seated, tip=300)
        assert r.status_code == 201, r.content
        started = r.json()
        assert started["amount"]["amount"] == due and started["tip"]["amount"] == 300
        assert started["client_secret"].endswith("_secret_fake") and started["publishable_key"]
        assert started["status"] == "pending"
        # While it is pending the balance is reserved: nobody can pay it again.
        again = self.pay(api, seated)
        assert again.status_code == 409 and again.json()["error"]["code"] == "nothing_due"
        with django_capture_on_commit_callbacks(execute=True):
            done = self.finish(api, seated, started)
        assert done.status_code == 200 and done.json()["status"] == "succeeded"
        assert done.json()["check_closed"] is True
        check = Check.objects.get()
        assert check.status == "closed" and check.paid_total == due and check.tip_total == 300
        receipt = api.get(t_url(seated, f"payments/{started['payment_id']}/receipt"))
        assert receipt.status_code == 200
        body = receipt.json()
        assert body["paid"]["amount"] == due and body["tip"]["amount"] == 300
        assert "server" not in body and "card" not in str(body).lower()
        sent = api.post(
            t_url(seated, f"payments/{started['payment_id']}/receipt/email"),
            {"email": "guest@example.test"},
            format="json",
        )
        assert sent.status_code == 200
        with django_capture_on_commit_callbacks(execute=True):
            api.post(
                t_url(seated, f"payments/{started['payment_id']}/receipt/email"),
                {"email": "other@example.test"},
                format="json",
            )
        assert any(m.to == ["other@example.test"] for m in mail.outbox)

    def test_foh06_split_the_check_in_even_shares(self, api, tenant_a, venue, seated) -> None:
        due = api.get(t_url(seated, "check")).json()["check"]["balance_due"]["amount"]
        first = self.pay(api, seated, ways=2).json()
        assert first["amount"]["amount"] == (due + 1) // 2
        assert self.finish(api, seated, first).json()["check_closed"] is False
        check = api.get(t_url(seated, "check")).json()["check"]
        assert check["balance_due"]["amount"] == due - first["amount"]["amount"]
        second = self.pay(api, seated)  # the last payer settles whatever is left
        assert second.status_code == 201
        assert second.json()["amount"]["amount"] == check["balance_due"]["amount"]
        assert self.finish(api, seated, second.json()).json()["check_closed"] is True
        assert Check.objects.get().paid_total == due

    def test_foh06_custom_amount_cannot_exceed_what_is_due(self, api, seated) -> None:
        due = api.get(t_url(seated, "check")).json()["check"]["balance_due"]["amount"]
        r = self.pay(api, seated, amount=due + 1)
        assert r.status_code == 422 and r.json()["error"]["code"] == "overpayment"
        assert self.pay(api, seated, amount=0).status_code == 422
        assert self.pay(api, seated, amount=-5).status_code == 422
        partial = self.pay(api, seated, amount=1000)
        assert partial.status_code == 201 and partial.json()["amount"]["amount"] == 1000
        rest = self.pay(api, seated, amount=due - 1000 + 1)
        assert rest.status_code == 422  # the pending 1000 is reserved

    def test_foh06_tip_is_bounded_by_the_check(self, api, seated) -> None:
        r = self.pay(api, seated, tip=10_000_000)
        assert r.status_code == 400 and "tip" in r.json()["error"]["fields"]

    def test_foh06_declined_card_leaves_payment_pending_and_retryable(self, api, seated) -> None:
        started = self.pay(api, seated).json()
        declined = self.finish(api, seated, started, approve=False)
        assert declined.status_code == 200 and declined.json()["status"] == "pending"
        retry = self.finish(api, seated, started, approve=True)
        assert retry.json()["status"] == "succeeded"

    def test_foh06_abandoned_payment_frees_the_balance(self, api, tenant_a, seated) -> None:
        started = self.pay(api, seated).json()
        assert payments.expire_stale_online_payments() == 0
        with freeze_time(
            timezone.now() + timedelta(minutes=payments.ONLINE_PAYMENT_TTL_MINUTES + 1)
        ):
            assert payments.expire_stale_online_payments() == 1
        check = api.get(t_url(seated, "check")).json()["check"]
        assert check["payable_now"] == check["balance_due"]
        late = api.post(
            t_url(seated, f"payments/{started['payment_id']}/confirm"), {}, format="json"
        )
        assert late.json()["status"] == "canceled"
        assert self.pay(api, seated).status_code == 201

    def test_foh06_replayed_start_returns_the_same_payment(self, api, seated) -> None:
        body = {"client_id": str(uuid.uuid4()), "tip": 100}
        a = api.post(t_url(seated, "payments"), body, format="json", **key())
        b = api.post(t_url(seated, "payments"), body, format="json", **key())
        assert a.status_code == b.status_code == 201
        assert a.json()["payment_id"] == b.json()["payment_id"]
        assert a.json()["client_secret"] == b.json()["client_secret"]

    def test_foh06_confirm_is_idempotent(self, api, seated) -> None:
        started = self.pay(api, seated).json()
        self.finish(api, seated, started)
        again = api.post(
            t_url(seated, f"payments/{started['payment_id']}/confirm"), {}, format="json"
        )
        assert again.status_code == 200 and again.json()["status"] == "succeeded"
        assert Check.objects.get().paid_total == started["amount"]["amount"]

    def test_foh06_online_declines_from_webhook_are_not_final(self, api, seated) -> None:
        started = self.pay(api, seated).json()
        payment = payment_selectors.get_payment(Check.objects.get().location, started["payment_id"])
        event = {
            "id": "evt_x",
            "type": "payment_intent.payment_failed",
            "data": {"object": {"id": payment.provider_intent_id}},
        }
        payments.record_stripe_event(event)
        payment.refresh_from_db()
        assert payment.status == "pending"

    def test_foh06_cannot_pay_until_staff_confirm_the_order(self, api, tenant_a, venue) -> None:
        seat(tenant_a, venue.tables["3"])
        token = table_token(tenant_a, venue.tables["3"])
        order(api, token, cart(venue.menu.fries))
        assert api.get(t_url(token, "check")).json()["check"]["awaiting_confirmation"] is True
        r = self.pay(api, token)
        assert r.status_code == 409 and r.json()["error"]["code"] == "orders_unconfirmed"

    def test_foh06_nothing_to_pay_on_an_empty_table(self, api, tenant_a, venue) -> None:
        seat(tenant_a, venue.tables["4"])
        token = table_token(tenant_a, venue.tables["4"])
        assert api.get(t_url(token, "check")).json()["check"] is None
        r = self.pay(api, token)
        assert r.status_code == 409 and r.json()["error"]["code"] == "no_check"

    def test_foh06_payments_off_is_not_found(self, api, tenant_a, seated) -> None:
        services.update_settings(
            location=tenant_a.location,
            data={"qr_payment_enabled": False},
            actor=tenant_a.user("gm"),
        )
        r = self.pay(api, seated)
        assert r.status_code == 404 and r.json()["error"]["code"] == "qr_disabled"


class TestStaffSide:
    def test_foh06_settings_and_qr_codes_need_public_manage(
        self, tenant_a, venue, client_for
    ) -> None:
        gm, server = client_for(tenant_a.user("gm")), client_for(tenant_a.user("server"))
        base = f"/api/v1/locations/{tenant_a.location.id}/public"
        got = gm.get(f"{base}/settings")
        assert got.status_code == 200 and got.json()["public_slug"] == SLUG
        assert server.get(f"{base}/settings").status_code == 403
        assert server.put(f"{base}/settings", {}, format="json").status_code == 403
        assert server.get(f"{base}/qr").status_code == 403
        assert server.post(f"{base}/qr/rotate", {}, format="json").status_code == 403
        rows = gm.get(f"{base}/qr").json()
        assert len(rows) == 6 and all(r["path"] == f"/t/{r['token']}" for r in rows)

    def test_foh06_rotating_invalidates_printed_codes(
        self, api, tenant_a, venue, client_for
    ) -> None:
        token = table_token(tenant_a, venue.tables["1"])
        assert api.get(t_url(token)).status_code == 200
        gm = client_for(tenant_a.user("gm"))
        r = gm.post(f"/api/v1/locations/{tenant_a.location.id}/public/qr/rotate", {}, format="json")
        assert r.status_code == 200 and r.json()["qr_token_version"] == 2
        old = api.get(t_url(token))
        assert old.status_code == 404 and old.json()["error"]["code"] == "link_expired"
        assert api.get(t_url(table_token(tenant_a, venue.tables["1"]))).status_code == 200

    def test_foh06_host_cannot_confirm_guest_orders(self, api, tenant_a, venue, client_for) -> None:
        seat(tenant_a, venue.tables["1"])
        order(api, table_token(tenant_a, venue.tables["1"]), cart(venue.menu.fries))
        guest_order = GuestOrder.objects.get()
        base = f"/api/v1/locations/{tenant_a.location.id}/guest-orders"
        host = client_for(tenant_a.user("host"))
        assert host.get(base).status_code == 200  # orders.view
        assert host.post(f"{base}/{guest_order.id}/confirm", {}, format="json").status_code == 403
        assert GuestOrder.objects.get().status == GuestOrderStatus.PENDING

    def test_foh06_settings_slug_is_unique_across_locations(
        self, tenant_a, tenant_b, venue, client_for
    ) -> None:
        make_floor(tenant_b)
        gm_b = client_for(tenant_b.user("gm"))
        r = gm_b.put(
            f"/api/v1/locations/{tenant_b.location.id}/public/settings",
            {"public_slug": SLUG},
            format="json",
        )
        assert r.status_code == 409 and r.json()["error"]["code"] == "slug_taken"
        ok = gm_b.put(
            f"/api/v1/locations/{tenant_b.location.id}/public/settings",
            {"public_slug": "bravo-grill", "booking_enabled": True},
            format="json",
        )
        assert ok.status_code == 200 and ok.json()["booking_enabled"] is True

    def test_foh06_settings_changes_are_audited(self, tenant_a, venue) -> None:
        from apps.audit.models import AuditEntry

        assert AuditEntry.objects.filter(action="public.settings_changed").exists()


def test_foh06_guests_on_the_table_are_never_exposed(api, tenant_a, venue) -> None:
    guest = Guest.objects.create(
        organization=tenant_a.org, first_name="Zelda", last_name="Private", phone="+15559990000"
    )
    from apps.floor import services as floor

    floor.seat(
        location=tenant_a.location,
        table_ids=[venue.tables["1"].id],
        covers=2,
        guest_id=guest.id,
        server_id=tenant_a.user("server").id,
    )
    token = table_token(tenant_a, venue.tables["1"])
    services.update_settings(
        location=tenant_a.location, data={"qr_auto_send": True}, actor=tenant_a.user("gm")
    )
    order(api, token, cart(venue.menu.fries))
    blob = "".join(api.get(t_url(token, path)).content.decode() for path in ("", "check", "menu"))
    for secret in ("Zelda", "Private", "5559990000", tenant_a.user("server").email):
        assert secret not in blob
    assert orders_selectors.open_checks(tenant_a.location).count() == 1
