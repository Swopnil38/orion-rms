"""PLT-03 AC: every API endpoint declares the permission it requires."""

import uuid

import pytest

from apps.accounts.permissions import ALL_PERMISSIONS
from apps.core.access import AUTHENTICATED, PUBLIC, SIGNED_PARTNER, WEBHOOK

from .routes import api_routes

VALID = ALL_PERMISSIONS | {PUBLIC, AUTHENTICATED, WEBHOOK, SIGNED_PARTNER}


def test_routes_are_discovered() -> None:
    assert len(api_routes()) >= 10


def test_every_endpoint_declares_a_known_permission() -> None:
    missing: list[str] = []
    unknown: list[str] = []
    for route in api_routes():
        assert route.view_class is not None, f"{route.pattern} is not a DRF view"
        declared = getattr(route.view_class, "required_permissions", {}) or {}
        key = route.action or route.method
        if key not in declared:
            missing.append(f"{route.method.upper()} /{route.pattern} ({key})")
        elif declared[key] not in VALID:
            unknown.append(f"{route.method.upper()} /{route.pattern}: {declared[key]}")
    assert not missing, "Endpoints without a declared permission:\n" + "\n".join(missing)
    assert not unknown, "Endpoints declaring unknown permissions:\n" + "\n".join(unknown)


def test_every_endpoint_uses_orion_permission_class() -> None:
    from apps.core.access import OrionPermission

    for route in api_routes():
        classes = route.view_class.permission_classes
        assert OrionPermission in classes, f"/{route.pattern} overrides permission_classes"


# --- The 'public' marker (FOH-05/FOH-06) -------------------------------------------------------
#
# ``PUBLIC`` means reachable by anyone, signed in or not, so it is the riskiest declaration an
# endpoint can make. Every PUBLIC route must be listed here with the reason it is public, so a
# new one cannot slip in unreviewed. Routes under ``public/`` (guest surfaces) are held to a
# stricter contract below: slug or signed-token scoped, throttled, no ambient credentials.

AUTH_FLOW = "sign-in / recovery flow: the caller has no session yet; throttled, CSRF enforced"
DEVICE_BOOT = "device bootstrap: a tablet has no session yet; its own cookie/code is the secret"
GUEST_BOOKING = "online booking widget (FOH-05): scoped by location slug or signed booking token"
GUEST_TABLE = "QR table ordering and pay (FOH-06): scoped by signed, expiring table token"
GUEST_FEEDBACK = "guest survey and unsubscribe links (GST-04/05): scoped by a signed or digested token"
OPEN_API = "public REST API (INT-10): Bearer API key, per-key scope and rate limit, org-scoped"
TABLE = "api/v1/public/tables/<str:token>"

PUBLIC_ENDPOINTS: dict[tuple[str, str], str] = {
    ("get", "api/v1/public/feedback/<str:token>"): GUEST_FEEDBACK,
    ("post", "api/v1/public/feedback/<str:token>"): GUEST_FEEDBACK,
    ("get", "api/v1/public/unsubscribe/<str:token>"): GUEST_FEEDBACK,
    ("post", "api/v1/public/unsubscribe/<str:token>"): GUEST_FEEDBACK,
    ("get", "api/v1/open/locations"): OPEN_API,
    ("get", "api/v1/open/menu"): OPEN_API,
    ("get", "api/v1/open/checks"): OPEN_API,
    ("get", "api/v1/open/sales"): OPEN_API,
    ("get", "api/v1/open/inventory"): OPEN_API,
    ("get", "api/v1/auth/csrf"): "issues the CSRF token before any form can post",
    ("post", "api/v1/auth/login"): AUTH_FLOW,
    ("post", "api/v1/auth/pin-login"): AUTH_FLOW + " (device-bound)",
    ("post", "api/v1/auth/password-reset"): AUTH_FLOW,
    ("post", "api/v1/auth/password-reset/confirm"): AUTH_FLOW,
    ("post", "api/v1/devices/register"): DEVICE_BOOT,
    ("get", "api/v1/devices/current"): DEVICE_BOOT,
    ("get", "api/v1/public/locations/<slug:slug>"): GUEST_BOOKING,
    ("get", "api/v1/public/locations/<slug:slug>/availability"): GUEST_BOOKING,
    ("get", "api/v1/public/locations/<slug:slug>/menu"): GUEST_BOOKING,
    ("post", "api/v1/public/locations/<slug:slug>/bookings"): GUEST_BOOKING,
    ("get", "api/v1/public/bookings/<str:token>"): GUEST_BOOKING,
    ("post", "api/v1/public/bookings/<str:token>/cancel"): GUEST_BOOKING,
    ("post", "api/v1/public/bookings/<str:token>/change"): GUEST_BOOKING,
    ("post", "api/v1/public/bookings/<str:token>/deposit"): GUEST_BOOKING,
    ("post", "api/v1/public/bookings/<str:token>/deposit/confirm"): GUEST_BOOKING,
    ("get", TABLE): GUEST_TABLE,
    ("get", TABLE + "/menu"): GUEST_TABLE,
    ("post", TABLE + "/orders"): GUEST_TABLE,
    ("get", TABLE + "/orders/<uuid:client_id>"): GUEST_TABLE,
    ("get", TABLE + "/check"): GUEST_TABLE,
    ("post", TABLE + "/payments"): GUEST_TABLE,
    ("post", TABLE + "/payments/<uuid:payment_id>/confirm"): GUEST_TABLE,
    ("get", TABLE + "/payments/<uuid:payment_id>/receipt"): GUEST_TABLE,
    ("post", TABLE + "/payments/<uuid:payment_id>/receipt/email"): GUEST_TABLE,
}
GUEST_PREFIX = "api/v1/public/"
# Public writes that create bookings, orders or payments must be replay-safe.
IDEMPOTENT_PUBLIC_WRITES = {
    ("post", "api/v1/public/locations/<slug:slug>/bookings"),
    ("post", TABLE + "/orders"),
    ("post", TABLE + "/payments"),
}


def _public_routes():  # type: ignore[no-untyped-def]
    return [
        r
        for r in api_routes()
        if r.view_class is not None
        and (getattr(r.view_class, "required_permissions", {}) or {}).get(r.action or r.method)
        == PUBLIC
    ]


def test_public_endpoints_are_exactly_the_reviewed_allowlist() -> None:
    actual = {(r.method, r.pattern) for r in _public_routes()}
    new = actual - set(PUBLIC_ENDPOINTS)
    assert not new, (
        "New PUBLIC endpoint(s): review them, then add to PUBLIC_ENDPOINTS with a reason:\n"
        + "\n".join(map(str, sorted(new)))
    )
    assert set(PUBLIC_ENDPOINTS) - actual == set(), "Stale PUBLIC_ENDPOINTS entries"


def test_guest_public_endpoints_meet_the_public_contract() -> None:
    from django.conf import settings
    from rest_framework.throttling import ScopedRateThrottle

    rates = settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    problems: list[str] = []
    for route in _public_routes():
        if not route.pattern.startswith(GUEST_PREFIX):
            continue
        view = route.view_class
        name = f"{route.method.upper()} /{route.pattern}"
        if "location_id" in route.params:
            problems.append(f"{name}: guest routes must not take a location_id from the URL")
        if not set(route.params) <= {"slug", "token", "client_id", "payment_id"}:
            problems.append(f"{name}: unexpected path parameters {route.params}")
        if "slug" not in route.params and "token" not in route.params:
            problems.append(f"{name}: must be scoped by a location slug or a signed token")
        if ScopedRateThrottle not in (view.throttle_classes or []):
            problems.append(f"{name}: not rate limited")
        elif getattr(view, "throttle_scope", None) not in rates:
            problems.append(f"{name}: throttle scope has no configured rate")
        if view.authentication_classes:
            problems.append(f"{name}: guest views must not read cookies or sessions")
        if not getattr(view, "public_no_csrf", False):
            problems.append(f"{name}: guest views carry no ambient credentials (public_no_csrf)")
        declared = set((getattr(view, "required_permissions", {}) or {}).values())
        if declared != {PUBLIC}:
            problems.append(f"{name}: mixes public and authenticated methods in one view")
        if (route.method, route.pattern) in IDEMPOTENT_PUBLIC_WRITES and not getattr(
            view, "idempotency_required", False
        ):
            problems.append(f"{name}: must require an Idempotency-Key")
    assert not problems, "\n".join(problems)


def test_csrf_opt_out_is_only_for_credential_free_public_views() -> None:
    """``public_no_csrf`` skips CSRF, which is only safe where no session or cookie can act."""
    for route in api_routes():
        view = route.view_class
        if view is None or not getattr(view, "public_no_csrf", False):
            continue
        assert not view.authentication_classes, (
            f"/{route.pattern}: opts out of CSRF but authenticates"
        )
        declared = set((getattr(view, "required_permissions", {}) or {}).values())
        assert declared == {PUBLIC}, f"/{route.pattern}: opts out of CSRF but is not purely public"


def _signed_partner_routes():  # type: ignore[no-untyped-def]
    out = []
    for route in api_routes():
        declared = getattr(route.view_class, "required_permissions", {}) or {}
        if declared.get(route.action or route.method) == SIGNED_PARTNER:
            out.append(route)
    return out


def test_signed_partner_routes_exist() -> None:
    assert _signed_partner_routes(), "expected routes marked SIGNED_PARTNER"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "route", _signed_partner_routes(), ids=lambda r: f"{r.method.upper()} /{r.pattern}"
)
def test_signed_partner_routes_reject_unsigned_requests(route, api) -> None:  # type: ignore[no-untyped-def]
    """SIGNED_PARTNER marker (INT-07, INT-09): tenant-less public URLs that must verify a
    per-connection signature. An unsigned call, or one for a store that does not exist, is 401
    with the same body, for every method on every marked route."""
    values = {k: f"x{uuid.uuid4().hex[:8]}" for k in route.params}
    if "provider" in values:
        values["provider"] = "ubereats"
    response = getattr(api, route.method)(route.path(**values), {}, format="json")
    assert response.status_code == 401, (route.pattern, response.status_code)
    assert response.json()["error"]["code"] == "invalid_signature"
