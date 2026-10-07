import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.accounts.models import Membership, User
from apps.accounts.permissions import Role
from apps.tenancy.models import Location, Organization

pytestmark = pytest.mark.django_db

ARGS = {
    "org": "Acme Bistro Group",
    "location": "Downtown",
    "owner_email": "Boss@Example.com",
    "owner_name": "Olivia Owner",
    "timezone": "America/Chicago",
    "currency": "usd",
}


def test_creates_org_location_and_owner(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("ORION_OWNER_PASSWORD", "a-long-unique-passphrase-2026")
    call_command("create_restaurant", **ARGS)
    org = Organization.objects.get(name="Acme Bistro Group")
    loc = Location.objects.get(organization=org)
    assert (loc.name, loc.timezone, loc.currency) == ("Downtown", "America/Chicago", "USD")
    owner = User.objects.get(email="boss@example.com")
    assert owner.check_password("a-long-unique-passphrase-2026")
    assert Membership.objects.filter(user=owner, organization=org, role=Role.OWNER).exists()


def test_refuses_duplicates_and_weak_password(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("ORION_OWNER_PASSWORD", "password")
    with pytest.raises(CommandError):
        call_command("create_restaurant", **ARGS)
    assert not Organization.objects.exists() and not User.objects.exists()

    monkeypatch.setenv("ORION_OWNER_PASSWORD", "a-long-unique-passphrase-2026")
    call_command("create_restaurant", **ARGS)
    with pytest.raises(CommandError):
        call_command("create_restaurant", **ARGS)


def test_rejects_bad_timezone(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("ORION_OWNER_PASSWORD", "a-long-unique-passphrase-2026")
    with pytest.raises(CommandError):
        call_command("create_restaurant", **{**ARGS, "timezone": "Mars/Base"})
