"""Abuse cases for the public guest surfaces: tampered and forged tokens, other locations' tables,
replays, cross-table payment ids, rate limits and CSRF/cookie handling."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone
from freezegun import freeze_time
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from apps.floor.models import Reservation
from apps.floor.tests.factories import make_floor
from apps.integrations import registry
from apps.menu.tests.factories import make_menu
from apps.orders.models import Check
from apps.payments import selectors as payment_selectors
from apps.public import services, tokens
from apps.public.models import GuestOrder
from tests.routes import api_routes

from .factories import booking_body, public_setup, seat, table_token

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(tenant_a, tenant_b):
    """Two restaurants, both with booking and QR ordering/pay on and a seated table 1."""
    out = {}
    for name, tenant, slug in (("a", tenant_a, "alpha-eats"), ("b", tenant_b, "bravo-grill")):
        _, tables = make_floor(tenant)
        menu = make_menu(tenant)
        public_setup(tenant, slug, qr_auto_send=True)
        seat(tenant, tables["1"])
        out[name] = type("W", (), {"tenant": tenant, "tables": tables, "menu": menu, "slug": slug})
    return out


def key() -> dict[str, str]:
    return {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}


def t_url(token: str, path: str = "") -> str:
    return f"/api/v1/public/tables/{token}" + (f"/{path}" if path else "")


def cart(item, client_id=None):
    return {
        "client_id": str(client_id or uuid.uuid4()),
        "items": [{"item_id": str(item.id), "quantity": 1}],
    }


def forge_table_token(location_id, table_id, *, version=1, ttl=timedelta(days=1)):
    """A genuinely signed token for any ids we pass (what a bug, not an attacker, could mint)."""
    return tokens.issue_table_token(
        location_id=location_id,
        table_id=table_id,
        version=version,
        expires_at=timezone.now() + ttl,
    )


TABLE_ENDPOINTS = [
    ("get", ""),
    ("get", "menu"),
    ("get", "check"),
    ("post", "orders"),
    ("post", "payments"),
]


def call(api, method, token, path, world_a):
    url = t_url(token, path)
    if method == "get":
        return api.get(url)
    body = (
        cart(world_a.menu.fries) if path == "orders" else {"client_id": str(uuid.uuid4()), "tip": 0}
    )
    return api.post(url, body, format="json", **key())


class TestTamperedTokens:
    @pytest.mark.parametrize(("method", "path"), TABLE_ENDPOINTS)
    def test_foh06_tampered_table_tokens_are_404_and_write_nothing(
        self, api, world, method, path
    ) -> None:
        good = table_token(world["a"].tenant, world["a"].tables["1"])
        flipped = good[:-1] + ("A" if good[-1] != "A" else "B")
        bad_tokens = [
            flipped,
            good[: len(good) // 2],
            good + "x",
            good.replace(":", "_"),
            "",  # (404 from routing, never a 5xx)
            "A" * 600,
        ]
        for token in bad_tokens:
            if not token:
                continue
            r = call(api, method, token, path, world["a"])
            assert r.status_code == 404, (token[:20], r.status_code, r.content)
        assert GuestOrder.objects.count() == 0 and Check.objects.count() == 0

    def test_foh06_body_edited_token_cannot_be_resigned(self, api, world) -> None:
        """Swapping the table id inside a valid token breaks the signature."""
        import base64
        import json
        import zlib

        a, b = world["a"], world["b"]
        good = table_token(a.tenant, a.tables["1"])
        payload, stamp, sig = good.split(":")
        raw = payload[1:] if payload.startswith(".") else payload
        data = json.loads(zlib.decompress(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))))
        data["t"] = str(b.tables["1"].id)
        fake = (
            base64.urlsafe_b64encode(zlib.compress(json.dumps(data).encode())).decode().rstrip("=")
        )
        forged = f".{fake}:{stamp}:{sig}"
        assert api.get(t_url(forged)).status_code == 404

    def test_foh06_expired_table_token_is_refused(self, api, world) -> None:
        a = world["a"]
        old = forge_table_token(a.tenant.location.id, a.tables["1"].id, ttl=timedelta(hours=1))
        with freeze_time(timezone.now() + timedelta(hours=2)):
            r = api.get(t_url(old))
        assert r.status_code == 404 and r.json()["error"]["code"] == "link_expired"

    def test_foh06_printed_codes_expire_after_a_year(self, api, world) -> None:
        a = world["a"]
        token = table_token(a.tenant, a.tables["1"])
        with freeze_time(timezone.now() + timedelta(days=services.QR_TOKEN_DAYS + 1)):
            assert api.get(t_url(token)).status_code == 404

    def test_foh06_old_key_version_stops_working(self, api, world) -> None:
        a = world["a"]
        stale = forge_table_token(a.tenant.location.id, a.tables["1"].id, version=0)
        assert api.get(t_url(stale)).status_code == 404

    def test_foh05_and_foh06_tokens_are_not_interchangeable(self, api, world) -> None:
        a = world["a"]
        booking = api.post(
            "/api/v1/public/locations/alpha-eats/bookings",
            booking_body(a.tenant),
            format="json",
            **key(),
        ).json()["manage_token"]
        assert api.get(t_url(booking)).status_code == 404
        assert (
            api.get(f"/api/v1/public/bookings/{table_token(a.tenant, a.tables['1'])}").status_code
            == 404
        )


class TestOtherTenantsAndTables:
    @pytest.mark.parametrize(("method", "path"), TABLE_ENDPOINTS)
    def test_foh06_other_locations_table_is_unreachable_with_a_mismatched_token(
        self, api, world, method, path
    ) -> None:
        a, b = world["a"], world["b"]
        # Location A's id with location B's table, and the reverse.
        for loc, table in ((a.tenant.location, b.tables["1"]), (b.tenant.location, a.tables["1"])):
            token = forge_table_token(loc.id, table.id)
            r = call(api, method, token, path, a)
            assert r.status_code == 404, (method, path, r.status_code)
        assert GuestOrder.objects.count() == 0

    def test_foh06_each_token_only_sees_its_own_tables_check(self, api, world) -> None:
        a, b = world["a"], world["b"]
        api.post(
            t_url(table_token(a.tenant, a.tables["1"]), "orders"),
            cart(a.menu.fries),
            format="json",
            **key(),
        )
        api.post(
            t_url(table_token(b.tenant, b.tables["1"]), "orders"),
            cart(b.menu.soda),
            format="json",
            **key(),
        )
        mine = api.get(t_url(table_token(a.tenant, a.tables["1"]), "check")).json()["check"]
        theirs = api.get(t_url(table_token(b.tenant, b.tables["1"]), "check")).json()["check"]
        assert [i["name"] for i in mine["items"]] == ["Fries"]
        assert [i["name"] for i in theirs["items"]] == ["Soda"]
        # Another table at the same location has its own, empty, check.
        seat(a.tenant, a.tables["2"])
        other = api.get(t_url(table_token(a.tenant, a.tables["2"]), "check")).json()
        assert other["check"] is None

    def test_foh06_cannot_order_other_organizations_items(self, api, world) -> None:
        a, b = world["a"], world["b"]
        r = api.post(
            t_url(table_token(a.tenant, a.tables["1"]), "orders"),
            cart(b.menu.burger),
            format="json",
            **key(),
        )
        assert r.status_code == 400 and r.json()["error"]["code"] == "item_unavailable"
        assert Check.objects.filter(organization=b.tenant.org).count() == 0

    def test_foh05_availability_and_booking_are_per_slug(self, api, world) -> None:
        a, b = world["a"], world["b"]
        for i in range(6):
            r = api.post(
                "/api/v1/public/locations/alpha-eats/bookings",
                booking_body(a.tenant, name=f"G{i}", phone=f"+1555777000{i}"),
                format="json",
                **key(),
            )
            assert r.status_code == 201
        full = api.post(
            "/api/v1/public/locations/alpha-eats/bookings",
            booking_body(a.tenant, name="X", phone="+15557779998"),
            format="json",
            **key(),
        )
        assert full.status_code == 422
        # The other restaurant is unaffected and its bookings are its own.
        ok = api.post(
            "/api/v1/public/locations/bravo-grill/bookings",
            booking_body(b.tenant),
            format="json",
            **key(),
        )
        assert ok.status_code == 201
        assert Reservation.objects.filter(location=b.tenant.location).count() == 1

    def test_foh05_guest_found_by_phone_is_never_exposed_or_changed(self, api, world) -> None:
        a = world["a"]
        from apps.guests.models import Guest

        existing = Guest.objects.create(
            organization=a.tenant.org,
            first_name="Regular",
            last_name="Customer",
            phone="+15557770001",
            notes="VIP, allergic to shellfish",
        )
        r = api.post(
            "/api/v1/public/locations/alpha-eats/bookings",
            booking_body(a.tenant, name="Someone Else", phone="+15557770001"),
            format="json",
            **key(),
        )
        assert r.status_code == 201
        text = r.content.decode()
        for leak in ("Regular", "Customer", "VIP", "shellfish"):
            assert leak not in text
        existing.refresh_from_db()
        assert existing.first_name == "Regular" and existing.notes.startswith("VIP")


class TestReplayAndCrossIds:
    def test_foh06_cart_client_id_cannot_be_reused_on_another_table(self, api, world) -> None:
        a = world["a"]
        seat(a.tenant, a.tables["2"])
        shared = uuid.uuid4()
        first = api.post(
            t_url(table_token(a.tenant, a.tables["1"]), "orders"),
            cart(a.menu.fries, shared),
            format="json",
            **key(),
        )
        assert first.status_code == 201
        second = api.post(
            t_url(table_token(a.tenant, a.tables["2"]), "orders"),
            cart(a.menu.fries, shared),
            format="json",
            **key(),
        )
        assert second.status_code == 409 and second.json()["error"]["code"] == "id_conflict"
        assert Check.objects.count() == 2 - 1 + 0 or Check.objects.count() == 1
        status = api.get(t_url(table_token(a.tenant, a.tables["2"]), f"orders/{shared}"))
        assert status.status_code == 404  # another table's order is invisible

    def _paid(self, api, tenant_world):
        token = table_token(tenant_world.tenant, tenant_world.tables["1"])
        api.post(t_url(token, "orders"), cart(tenant_world.menu.fries), format="json", **key())
        started = api.post(
            t_url(token, "payments"),
            {"client_id": str(uuid.uuid4())},
            format="json",
            **key(),
        ).json()
        payment = payment_selectors.get_payment(tenant_world.tenant.location, started["payment_id"])
        registry.fake_gateway().complete_in_browser(payment.provider_intent_id)
        assert (
            api.post(
                t_url(token, f"payments/{started['payment_id']}/confirm"), {}, format="json"
            ).json()["status"]
            == "succeeded"
        )
        return token, started

    def test_foh06_payment_ids_are_scoped_to_the_tables_check(self, api, world) -> None:
        a, b = world["a"], world["b"]
        seat(a.tenant, a.tables["2"])
        _token1, started = self._paid(api, a)
        pid = started["payment_id"]
        token2 = table_token(a.tenant, a.tables["2"])
        token_b = table_token(b.tenant, b.tables["1"])
        for other in (token2, token_b):
            assert (
                api.post(t_url(other, f"payments/{pid}/confirm"), {}, format="json").status_code
                == 404
            )
            assert api.get(t_url(other, f"payments/{pid}/receipt")).status_code == 404
            r = api.post(
                t_url(other, f"payments/{pid}/receipt/email"),
                {"email": "spy@example.test"},
                format="json",
            )
            assert r.status_code == 404
        assert api.get(t_url(_token1, f"payments/{pid}/receipt")).status_code == 200

    def test_foh06_payment_client_id_cannot_be_replayed_on_another_table(self, api, world) -> None:
        a = world["a"]
        seat(a.tenant, a.tables["2"])
        token2 = table_token(a.tenant, a.tables["2"])
        api.post(t_url(token2, "orders"), cart(a.menu.soda), format="json", **key())
        token1 = table_token(a.tenant, a.tables["1"])
        api.post(t_url(token1, "orders"), cart(a.menu.fries), format="json", **key())
        shared = str(uuid.uuid4())
        first = api.post(t_url(token1, "payments"), {"client_id": shared}, format="json", **key())
        assert first.status_code == 201
        stolen = api.post(t_url(token2, "payments"), {"client_id": shared}, format="json", **key())
        assert stolen.status_code == 409 and stolen.json()["error"]["code"] == "id_conflict"

    def test_foh06_cannot_pay_twice_after_the_check_is_paid(self, api, world) -> None:
        a = world["a"]
        token, started = self._paid(api, a)
        again = api.post(
            t_url(token, "payments"), {"client_id": str(uuid.uuid4())}, format="json", **key()
        )
        assert again.status_code == 409  # the check closed: nothing left to pay
        check = Check.objects.get(
            pk=payment_selectors.get_payment(a.tenant.location, started["payment_id"]).check_ref_id
        )
        assert check.paid_total == check.total

    def test_foh06_gateway_failure_does_not_leak_or_strand_a_hold(
        self, api, world, monkeypatch
    ) -> None:
        a = world["a"]
        token = table_token(a.tenant, a.tables["1"])
        api.post(t_url(token, "orders"), cart(a.menu.fries), format="json", **key())

        def boom(*args, **kwargs):
            raise RuntimeError("stripe down")

        monkeypatch.setattr(registry.fake_gateway(), "create_online_intent", boom)
        r = api.post(
            t_url(token, "payments"), {"client_id": str(uuid.uuid4())}, format="json", **key()
        )
        assert r.status_code == 422 and r.json()["error"]["code"] == "payment_unavailable"
        assert "stripe" not in r.content.decode().lower()
        check = api.get(t_url(token, "check")).json()["check"]
        assert check["payable_now"] == check["balance_due"]  # nothing is stuck reserved


class TestGarbageOnEveryPublicRoute:
    def test_every_guest_route_rejects_garbage_ids_without_5xx_or_data(self, api, world) -> None:
        rows = [
            r
            for r in api_routes()
            if r.pattern.startswith("api/v1/public/") and r.view_class is not None
        ]
        assert len(rows) >= 15
        for route in rows:
            values = {
                "slug": "no-such-place",
                "token": "garbage",
                "client_id": uuid.uuid4(),
                "payment_id": uuid.uuid4(),
            }
            url = "/" + route.pattern
            for name, value in values.items():
                url = url.replace(f"<slug:{name}>", str(value)).replace(f"<str:{name}>", str(value))
                url = url.replace(f"<uuid:{name}>", str(value))
            response = getattr(api, route.method)(url, {}, format="json", **key())
            assert response.status_code in (400, 404), (route.method, url, response.status_code)
            assert response.json()["error"]["code"] in ("not_found", "invalid"), (url,)


class TestRateLimitAndCsrf:
    def test_foh05_public_endpoints_are_rate_limited(self, api, world, monkeypatch) -> None:
        cache.clear()
        monkeypatch.setattr(
            ScopedRateThrottle,
            "THROTTLE_RATES",
            {
                "public": "3/min",
                "public_booking": "2/min",
                "public_order": "2/min",
                "public_pay": "2/min",
            },
        )
        codes = [api.get("/api/v1/public/locations/alpha-eats").status_code for _ in range(5)]
        assert codes[:3] == [200, 200, 200] and codes[3:] == [429, 429]
        cache.clear()
        book = [
            api.post(
                "/api/v1/public/locations/alpha-eats/bookings",
                booking_body(world["a"].tenant, name=f"R{i}", phone=f"+1555770000{i}"),
                format="json",
                **key(),
            ).status_code
            for i in range(4)
        ]
        assert book[:2] == [201, 201] and set(book[2:]) == {429}
        cache.clear()

    def test_public_writes_work_cross_site_but_never_act_as_a_signed_in_user(
        self, world, client_for
    ) -> None:
        """A guest page on another origin has no CSRF cookie; and a staff session cookie sent
        along is ignored (the endpoints have no ambient credentials to forge)."""
        a = world["a"]
        strict = APIClient(enforce_csrf_checks=True)
        r = strict.post(
            "/api/v1/public/locations/alpha-eats/bookings",
            booking_body(a.tenant),
            format="json",
            **key(),
        )
        assert r.status_code == 201
        staff = client_for(a.tenant.user("gm"))
        staff.handler.enforce_csrf_checks = True
        r = staff.post(
            "/api/v1/public/locations/alpha-eats/bookings",
            booking_body(a.tenant, name="Cookie Carrier", phone="+15557771111"),
            format="json",
            **key(),
        )
        assert r.status_code == 201
        assert Reservation.objects.order_by("-created_at").first().created_by is None

    def test_staff_login_still_enforces_csrf(self, tenant_a) -> None:
        strict = APIClient(enforce_csrf_checks=True)
        r = strict.post(
            "/api/v1/auth/login",
            {"email": tenant_a.user("gm").email, "password": "x"},
            format="json",
        )
        assert r.status_code == 403

    def test_foh05_reusing_an_idempotency_key_for_a_different_booking_is_rejected(
        self, api, world
    ) -> None:
        a = world["a"]
        headers = key()
        first = api.post(
            "/api/v1/public/locations/alpha-eats/bookings",
            booking_body(a.tenant),
            format="json",
            **headers,
        )
        other = api.post(
            "/api/v1/public/locations/alpha-eats/bookings",
            booking_body(a.tenant, name="Different"),
            format="json",
            **headers,
        )
        assert first.status_code == 201 and other.status_code in (409, 422)
        assert Reservation.objects.count() == 1
