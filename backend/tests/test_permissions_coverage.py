"""PLT-03 AC: every API endpoint declares the permission it requires."""

from apps.accounts.permissions import ALL_PERMISSIONS
from apps.core.access import AUTHENTICATED, PUBLIC, WEBHOOK

from .routes import api_routes

VALID = ALL_PERMISSIONS | {PUBLIC, AUTHENTICATED, WEBHOOK}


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
