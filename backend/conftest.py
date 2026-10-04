"""Shared pytest fixtures: factories for two isolated organizations and API clients."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from rest_framework.test import APIClient

from apps.accounts import services as accounts_services
from apps.accounts.models import User
from apps.accounts.permissions import Role
from apps.tenancy import services as tenancy_services
from apps.tenancy.models import Location, Organization

PASSWORD = "correct-horse-battery-staple"


@dataclass
class Tenant:
    org: Organization
    location: Location
    users: dict[str, User]

    def user(self, role: str) -> User:
        return self.users[role]


def make_tenant(name: str) -> Tenant:
    org = tenancy_services.create_organization(name=name)
    brand = tenancy_services.create_brand(organization=org, name=f"{name} Brand")
    location = tenancy_services.create_location(brand=brand, name=f"{name} Main")
    users: dict[str, User] = {}
    for i, role in enumerate(Role.values):
        user = accounts_services.create_user(
            email=f"{role}@{org.slug}.test", full_name=f"{role} {name}", password=PASSWORD
        )
        accounts_services.grant_role(
            user=user,
            organization=org,
            role=role,
            location=None if role == Role.OWNER else location,
        )
        accounts_services.set_pin(user=user, organization=org, pin=f"{1000 + i * 111}")
        users[role] = user
    return Tenant(org=org, location=location, users=users)


@pytest.fixture
def tenant_a(db: Any) -> Tenant:
    return make_tenant("Alpha Eats")


@pytest.fixture
def tenant_b(db: Any) -> Tenant:
    return make_tenant("Bravo Grill")


@pytest.fixture
def api() -> APIClient:
    return APIClient()


@pytest.fixture
def client_for(db: Any) -> Any:
    def _client(user: User) -> APIClient:
        client = APIClient()
        client.force_login(user)
        return client

    return _client
