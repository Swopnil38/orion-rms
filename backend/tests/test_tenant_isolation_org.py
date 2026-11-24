"""PLT-01 AC, organisation-level routes: Org B's users never see Org A's data.

``test_tenant_isolation.py`` covers every route with a ``location_id``. These routes have none
(they span the caller's own locations), so each is checked explicitly.
"""

import pytest


@pytest.mark.django_db
def test_plt01_org_overview_lists_only_own_locations(tenant_a, tenant_b, client_for) -> None:
    rows = client_for(tenant_b.user("owner")).get("/api/v1/org/overview").json()
    assert rows, "the owner of org B should see org B's location"
    assert {str(r["location_id"]) for r in rows} == {str(tenant_b.location.id)}


@pytest.mark.django_db
def test_plt01_org_overview_ignores_a_foreign_organization_filter(
    tenant_a, tenant_b, client_for
) -> None:
    response = client_for(tenant_b.user("owner")).get(
        "/api/v1/org/overview", {"organization": str(tenant_a.org.id)}
    )
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.django_db
def test_plt01_org_pnl_rejects_a_foreign_location(tenant_a, tenant_b, client_for) -> None:
    owner_b = client_for(tenant_b.user("owner"))
    assert (
        owner_b.get("/api/v1/org/pnl", {"locations": str(tenant_a.location.id)}).status_code == 404
    )
    body = owner_b.get("/api/v1/org/pnl").json()
    assert {str(r["location_id"]) for r in body["locations"]} == {str(tenant_b.location.id)}


@pytest.mark.django_db
def test_plt01_notifications_are_per_user(tenant_a, tenant_b, client_for) -> None:
    from apps.notifications import services as notifications

    notifications.notify(
        user_id=tenant_a.user("owner").pk,
        organization_id=tenant_a.org.id,
        kind="test.isolation",
        title="Only for org A",
        body="secret",
    )
    seen = client_for(tenant_b.user("owner")).get("/api/v1/notifications").json()
    assert "Only for org A" not in str(seen)
