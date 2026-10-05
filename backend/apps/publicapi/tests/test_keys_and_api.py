"""INT-10 API keys (hashed, scoped, rate limited, owner-managed) and the public read API."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone
from freezegun import freeze_time

from apps.audit.models import AuditEntry
from apps.core.crypto import keyed_digest
from apps.core.models import IdempotencyRecord
from apps.orders import services as orders
from apps.payments import services as payments
from apps.payments.tests.factories import open_drawer, ready_check
from apps.publicapi.models import ApiKey

from .conftest import bearer

pytestmark = pytest.mark.django_db


def mgmt(tenant) -> str:  # type: ignore[no-untyped-def]
    return f"/api/v1/locations/{tenant.location.id}"


# --- Management ----------------------------------------------------------------------------------


def test_int10_key_is_shown_once_and_stored_only_as_a_hash(tenant_a, client_for) -> None:
    c = client_for(tenant_a.user("owner"))
    r = c.post(
        mgmt(tenant_a) + "/api-keys",
        {"name": "Accounting bot", "scopes": ["sales:read"], "rate_limit_per_minute": 120},
        format="json",
        HTTP_IDEMPOTENCY_KEY="k-1",
    )
    assert r.status_code == 201 and r.headers["Cache-Control"] == "no-store"
    plaintext = r.json()["key"]
    assert plaintext.startswith("ok_") and r.json()["prefix"] in plaintext
    row = ApiKey.objects.get()
    assert row.key_hash == keyed_digest(plaintext, purpose="api-key")
    assert plaintext not in row.key_hash and plaintext not in str(row.__dict__)
    # Never returned again, and the one-time secret is not kept in the idempotency store.
    listing = c.get(mgmt(tenant_a) + "/api-keys").json()
    assert "key" not in listing[0] and listing[0]["prefix"] == row.prefix
    assert not IdempotencyRecord.objects.filter(key="k-1").exists()
    assert AuditEntry.objects.filter(action="api_key.created", object_id=str(row.id)).exists()


def test_int10_key_validation(tenant_a, client_for) -> None:
    c = client_for(tenant_a.user("owner"))
    url = mgmt(tenant_a) + "/api-keys"
    ok = {"name": "n", "scopes": ["menu:read"]}
    assert c.post(url, {**ok, "scopes": []}, format="json").status_code == 400
    assert c.post(url, {**ok, "scopes": ["admin"]}, format="json").status_code == 400
    assert c.post(url, {**ok, "rate_limit_per_minute": 0}, format="json").status_code == 400
    assert c.post(url, {**ok, "rate_limit_per_minute": 999_999}, format="json").status_code == 400
    past = (timezone.now() - timedelta(days=1)).isoformat()
    assert c.post(url, {**ok, "expires_at": past}, format="json").status_code == 400
    assert c.post(url, {"scopes": ["menu:read"]}, format="json").status_code == 400


@pytest.mark.parametrize("role", ["gm", "shift_manager", "chef", "server", "cashier", "host"])
def test_int10_only_the_owner_manages_keys_and_webhooks(tenant_a, client_for, role) -> None:
    c = client_for(tenant_a.user(role))
    for method, path in [
        ("get", "/api-keys"),
        ("post", "/api-keys"),
        ("get", "/webhook-endpoints"),
        ("post", "/webhook-endpoints"),
        ("get", "/webhook-deliveries"),
    ]:
        r = getattr(c, method)(mgmt(tenant_a) + path, {}, format="json")
        assert r.status_code == 403, (role, method, path)


def test_int10_owner_revokes_a_key_and_it_stops_working_at_once(
    tenant_a, make_key, client_for
) -> None:
    key, plaintext = make_key()
    client = bearer(plaintext)
    assert client.get("/api/v1/public/locations").status_code == 200
    owner = client_for(tenant_a.user("owner"))
    assert owner.delete(mgmt(tenant_a) + f"/api-keys/{key.id}").status_code == 204
    assert client.get("/api/v1/public/locations").status_code == 401
    assert owner.delete(mgmt(tenant_a) + f"/api-keys/{key.id}").status_code == 204  # idempotent
    assert AuditEntry.objects.filter(action="api_key.revoked").count() == 1
    assert owner.get(mgmt(tenant_a) + "/api-keys").json()[0]["revoked_at"]


def test_int10_other_orgs_keys_are_invisible_to_manage(
    tenant_a, tenant_b, make_key, client_for
) -> None:
    key, _ = make_key()
    other = client_for(tenant_b.user("owner"))
    assert other.get(mgmt(tenant_b) + "/api-keys").json() == []
    assert other.delete(mgmt(tenant_b) + f"/api-keys/{key.id}").status_code == 404
    assert ApiKey.objects.get(pk=key.pk).revoked_at is None


# --- Authentication, scopes, rate limits ---------------------------------------------------------


def test_int10_bad_credentials_are_rejected_uniformly(tenant_a, make_key, api) -> None:
    key, plaintext = make_key()
    for header in [None, "Bearer", "Bearer nope", f"Basic {plaintext}", "Bearer ok_" + "x" * 200]:
        client = type(api)()
        if header:
            client.credentials(HTTP_AUTHORIZATION=header)
        r = client.get("/api/v1/public/locations")
        assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_api_key", header
    # A logged-in browser session is not an API credential.
    assert api.get("/api/v1/public/locations").status_code == 401
    _, plain = make_key(expires_at=timezone.now() + timedelta(seconds=30))
    with freeze_time(timezone.now() + timedelta(minutes=5)):
        assert bearer(plain).get("/api/v1/public/locations").status_code == 401
    assert key


def test_int10_scopes_limit_each_endpoint(tenant_a, make_key) -> None:
    _, plaintext = make_key(scopes=["menu:read"])
    client = bearer(plaintext)
    loc = tenant_a.location.id
    assert client.get("/api/v1/public/menu", {"location": loc}).status_code == 200
    for path in ("checks", "sales", "inventory"):
        r = client.get(f"/api/v1/public/{path}", {"location": loc})
        assert r.status_code == 403 and r.json()["error"]["code"] == "insufficient_scope", path
    assert client.get("/api/v1/public/locations").status_code == 200  # any valid key


def test_int10_every_public_route_declares_a_scope() -> None:
    from apps.publicapi.api.views import ApiKeyAPIView
    from tests.routes import api_routes

    public = [r for r in api_routes() if r.pattern.startswith("api/v1/public/")]
    assert len(public) >= 5
    for route in public:
        assert issubclass(route.view_class, ApiKeyAPIView), route.pattern
        assert "get" in route.view_class.required_scopes, route.pattern
        assert route.method == "get", "the public API is read-only"


def test_int10_per_key_rate_limit_with_headers_and_reset(tenant_a, make_key) -> None:
    _, slow = make_key(rate=2)
    _, other = make_key(rate=2)
    with freeze_time("2026-10-05 12:00:10") as clock:
        client = bearer(slow)
        first = client.get("/api/v1/public/locations")
        assert (
            first.headers["X-RateLimit-Limit"] == "2"
            and first.headers["X-RateLimit-Remaining"] == "1"
        )
        assert client.get("/api/v1/public/locations").status_code == 200
        limited = client.get("/api/v1/public/locations")
        assert limited.status_code == 429 and limited.json()["error"]["code"] == "rate_limited"
        assert limited.headers["Retry-After"] == "50"
        assert bearer(other).get("/api/v1/public/locations").status_code == 200  # own budget
        clock.tick(timedelta(seconds=51))
        assert client.get("/api/v1/public/locations").status_code == 200


def test_int10_last_used_is_recorded(tenant_a, make_key) -> None:
    key, plaintext = make_key()
    assert key.last_used_at is None
    bearer(plaintext).get("/api/v1/public/locations")
    key.refresh_from_db()
    assert key.last_used_at is not None


# --- Read endpoints ------------------------------------------------------------------------------


def test_int10_menu_endpoint(tenant_a, tenant_b, menu, make_key) -> None:
    _, plaintext = make_key()
    r = bearer(plaintext).get("/api/v1/public/menu", {"location": tenant_a.location.id})
    assert r.status_code == 200
    body = r.json()
    names = {i["name"]: i for i in body["items"]}
    assert names["Burger"]["price"] == 1650 and isinstance(names["Burger"]["price"], int)
    assert body["currency"] == "USD" and body["categories"][0]["name"] == "Mains"
    assert "station" not in names["Burger"]  # internal fields stay internal


def test_int10_location_param_is_required_and_org_scoped(tenant_a, tenant_b, make_key) -> None:
    _, plaintext = make_key()
    client = bearer(plaintext)
    assert client.get("/api/v1/public/menu").status_code == 400
    assert client.get("/api/v1/public/menu", {"location": "nope"}).status_code == 400
    r = client.get("/api/v1/public/menu", {"location": tenant_b.location.id})
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    for path in ("checks", "sales", "inventory"):
        assert (
            client.get(f"/api/v1/public/{path}", {"location": tenant_b.location.id}).status_code
            == 404
        )
    ids = [x["id"] for x in client.get("/api/v1/public/locations").json()]
    assert ids == [str(tenant_a.location.id)]


def test_int10_checks_and_sales_endpoints(tenant_a, menu, make_key) -> None:
    with freeze_time("2026-10-05 20:00:00"):
        open_drawer(tenant_a)
        check = ready_check(tenant_a, menu)
        payments.pay_cash(
            location=tenant_a.location,
            check_id=check.id,
            amount=int(check.total),
            tendered=int(check.total) + 100,
            tip=100,
            actor=tenant_a.user("cashier"),
        )
        done = orders.close_check(check=check, actor=tenant_a.user("server"))
        _, plaintext = make_key()
        client = bearer(plaintext)
        loc = tenant_a.location.id
        r = client.get("/api/v1/public/checks", {"location": loc})
        assert r.status_code == 200
        page = r.json()
        assert page["count"] == 1 and page["currency"] == "USD"
        row = page["results"][0]
        assert row["total"] == int(done.total) and row["status"] == "closed"
        assert {ln["name"] for ln in row["lines"]} == {"Fries", "Soda"}
        assert "server" not in row and "guest" not in row  # no staff or guest personal data
        assert client.get("/api/v1/public/checks", {"location": loc, "limit": 0}).status_code == 400
        assert (
            client.get("/api/v1/public/checks", {"location": loc, "business_day": "x"}).status_code
            == 400
        )
        empty = client.get("/api/v1/public/checks", {"location": loc, "offset": 5}).json()
        assert empty["count"] == 1 and empty["results"] == []

        sales = client.get("/api/v1/public/sales", {"location": loc}).json()
        (day,) = sales["days"]
        assert day["checks"] == 1 and day["tips"] == 100
        assert day["net"] == int(done.total) - int(done.tax_total)
        assert day["by_tender"][0]["tender"] == "cash"
        too_long = client.get(
            "/api/v1/public/sales", {"location": loc, "start": "2026-01-01", "end": "2026-10-05"}
        )
        assert too_long.status_code == 400


def test_int10_inventory_endpoint(tenant_a, make_key) -> None:
    from apps.inventory.tests.factories import make_kitchen, stock_up

    k = make_kitchen(tenant_a)
    stock_up(tenant_a, k.potato, 5000, 1)
    _, plaintext = make_key()
    rows = (
        bearer(plaintext).get("/api/v1/public/inventory", {"location": tenant_a.location.id}).json()
    )
    potato = next(r for r in rows if r["name"] == "Potato")
    assert potato["on_hand"].startswith("5000") and potato["below_reorder"] is False
