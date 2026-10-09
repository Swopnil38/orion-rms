import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.accounts import services as accounts_services
from apps.accounts.models import User
from apps.accounts.permissions import Role
from apps.tenancy import services as tenancy_services

pytestmark = pytest.mark.django_db


def _owner(email: str, role: str = Role.OWNER) -> User:
    org = tenancy_services.create_organization(name=f"Org {email}")
    user = accounts_services.create_user(
        email=email, full_name="Olivia", password="old-passphrase-1"
    )
    accounts_services.grant_role(user=user, organization=org, role=role)
    return user


def test_resets_an_owner_password(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    owner = _owner("boss@example.com")
    monkeypatch.setenv("ORION_OWNER_PASSWORD", "a-long-unique-passphrase-2026")
    call_command("reset_owner_password", email="Boss@Example.com")
    owner.refresh_from_db()
    assert owner.check_password("a-long-unique-passphrase-2026")


def test_refuses_weak_password_missing_user_and_non_owner(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    owner = _owner("boss@example.com")
    gm = _owner("gm@example.com", role=Role.GM)
    monkeypatch.setenv("ORION_OWNER_PASSWORD", "short")
    with pytest.raises(CommandError):
        call_command("reset_owner_password", email="boss@example.com")
    monkeypatch.setenv("ORION_OWNER_PASSWORD", "a-long-unique-passphrase-2026")
    with pytest.raises(CommandError):
        call_command("reset_owner_password", email="nobody@example.com")
    with pytest.raises(CommandError):
        call_command("reset_owner_password", email="gm@example.com")
    owner.refresh_from_db()
    gm.refresh_from_db()
    assert owner.check_password("old-passphrase-1") and gm.check_password("old-passphrase-1")


def test_ignores_stray_whitespace_around_the_password(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    owner = _owner("boss@example.com")
    monkeypatch.setenv("ORION_OWNER_PASSWORD", "  a-long-unique-passphrase-2026\n")
    call_command("reset_owner_password", email="boss@example.com")
    owner.refresh_from_db()
    assert owner.check_password("a-long-unique-passphrase-2026")
