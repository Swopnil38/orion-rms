import pytest

from apps.accounts import services
from apps.accounts.permissions import ALL_PERMISSIONS, PERMISSION_ROLES, Role, permissions_for_roles
from apps.core import errors

pytestmark = pytest.mark.django_db


def test_pin_must_be_4_to_6_digits(tenant_a) -> None:  # type: ignore[no-untyped-def]
    user = tenant_a.user("server")
    for bad in ["123", "1234567", "12a4", ""]:
        with pytest.raises(errors.ValidationError):
            services.set_pin(user=user, organization=tenant_a.org, pin=bad)


def test_pin_is_unique_within_an_org(tenant_a) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(errors.ValidationError) as exc:
        services.set_pin(user=tenant_a.user("cook"), organization=tenant_a.org, pin="1000")
    assert exc.value.code == "pin_taken"


def test_pin_is_not_stored_in_plain_text(tenant_a) -> None:  # type: ignore[no-untyped-def]
    from apps.accounts.models import StaffPin

    pin = StaffPin.objects.get(user=tenant_a.user("owner"))
    assert "1000" not in pin.pin_digest and len(pin.pin_digest) == 64


def test_grant_role_rejects_location_from_other_org(tenant_a, tenant_b) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(errors.ValidationError):
        services.grant_role(
            user=tenant_a.user("server"),
            organization=tenant_a.org,
            role=Role.SERVER,
            location=tenant_b.location,
        )


def test_every_permission_has_at_least_one_role() -> None:
    assert all(PERMISSION_ROLES[p] for p in ALL_PERMISSIONS)


def test_permissions_union_across_roles() -> None:
    assert "devices.manage" not in permissions_for_roles({Role.SERVER})
    assert "devices.manage" in permissions_for_roles({Role.SERVER, Role.GM})
