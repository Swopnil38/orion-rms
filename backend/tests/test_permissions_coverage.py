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
