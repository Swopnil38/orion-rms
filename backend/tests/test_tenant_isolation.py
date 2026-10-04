"""PLT-01 AC: a user of Org A can never read or write Org B data via any endpoint.

Every location-scoped route is called, with every method it supports, by Org B's owner
(who holds every permission in Org B) against Org A's location. All must return 404.
"""

import uuid

import pytest

from .routes import api_routes


def _location_routes():  # type: ignore[no-untyped-def]
    return [r for r in api_routes() if "location_id" in r.params]


def test_location_routes_exist() -> None:
    assert _location_routes(), "expected location-scoped routes"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "route", _location_routes(), ids=lambda r: f"{r.method.upper()} /{r.pattern}"
)
def test_other_org_gets_404_on_every_location_route(  # type: ignore[no-untyped-def]
    route, tenant_a, tenant_b, client_for
) -> None:
    client = client_for(tenant_b.user("owner"))
    values = {p: uuid.uuid4() for p in route.params}
    values["location_id"] = tenant_a.location.id
    response = getattr(client, route.method)(
        route.path(**values), {}, format="json", HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4())
    )
    assert response.status_code == 404, (route.pattern, response.status_code, response.content)
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.django_db
def test_location_list_only_shows_own_org(tenant_a, tenant_b, client_for) -> None:  # type: ignore[no-untyped-def]
    response = client_for(tenant_b.user("gm")).get("/api/v1/locations")
    assert response.status_code == 200
    ids = {row["location"]["id"] for row in response.json()}
    assert ids == {str(tenant_b.location.id)}


@pytest.mark.django_db
def test_unauthenticated_location_routes_return_401(tenant_a, api) -> None:  # type: ignore[no-untyped-def]
    for route in _location_routes():
        values = {p: uuid.uuid4() for p in route.params}
        values["location_id"] = tenant_a.location.id
        response = getattr(api, route.method)(
            route.path(**values), {}, format="json", HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4())
        )
        assert response.status_code == 401, route.pattern
