from datetime import UTC, datetime

import pytest

from apps.audit.models import AuditEntry
from apps.guests import registry, services
from apps.guests.models import Guest

pytestmark = pytest.mark.django_db


def url(tenant, path: str = "") -> str:
    return f"/api/v1/locations/{tenant.location.id}/guests{path}"


def test_gst01_host_creates_and_searches_guest(tenant_a, client_for) -> None:
    host = client_for(tenant_a.user("host"))
    r = host.post(
        url(tenant_a),
        {
            "first_name": "Ada",
            "last_name": "Lovelace",
            "phone": "(555) 010-2030",
            "allergies": ["nuts"],
            "notes": "Window seat",
        },
        format="json",
    )
    assert r.status_code == 201, r.content
    assert r.json()["phone"] == "+15550102030"
    for q in ("ada", "Lovelace", "010-2030", "Ada Lovelace"):
        assert [g["first_name"] for g in host.get(url(tenant_a), {"q": q}).json()] == ["Ada"], q


def test_gst01_find_or_create_matches_phone(tenant_a) -> None:
    a = services.find_or_create(organization=tenant_a.org, name="Bo Diddley", phone="555 222 3333")
    b = services.find_or_create(
        organization=tenant_a.org, name="Someone else", phone="+1 555-222-3333"
    )
    assert a == b


def test_gst01_visits_are_idempotent(tenant_a) -> None:
    g = services.create_guest(organization=tenant_a.org, data={"first_name": "Cy"})
    when = datetime(2026, 10, 1, 19, tzinfo=UTC)
    for _ in range(2):
        services.record_visit(
            guest_id=g.id,
            location=tenant_a.location,
            source="check",
            source_id="c1",
            visited_at=when,
            spend=5000,
        )
    g.refresh_from_db()
    assert g.visit_count == 1 and g.last_visit_at == when


def test_guest_requires_some_identity(tenant_a, client_for) -> None:
    r = client_for(tenant_a.user("host")).post(url(tenant_a), {"notes": "x"}, format="json")
    assert r.status_code == 400


def test_cook_cannot_see_guests(tenant_a, client_for) -> None:
    assert client_for(tenant_a.user("cook")).get(url(tenant_a)).status_code == 403


def test_gst06_export_and_anonymize(tenant_a, client_for) -> None:
    g = services.create_guest(
        organization=tenant_a.org, data={"first_name": "Di", "email": "di@example.com"}
    )
    services.record_visit(
        guest_id=g.id,
        location=tenant_a.location,
        source="check",
        source_id="c9",
        visited_at=datetime(2026, 10, 1, tzinfo=UTC),
        spend=1234,
    )
    seen = []
    registry.register(
        "test_provider",
        export=lambda gid: [{"x": str(gid)}],
        anonymize=lambda gid: seen.append(gid) or 1,
    )
    try:
        host = client_for(tenant_a.user("host"))
        assert host.post(url(tenant_a, f"/{g.id}/export")).status_code == 403
        gm = client_for(tenant_a.user("gm"))
        body = gm.post(url(tenant_a, f"/{g.id}/export")).json()
        assert body["guest"]["email"] == "di@example.com"
        assert body["visits"][0]["spend"] == 1234
        assert body["test_provider"] == [{"x": str(g.id)}]
        assert (
            gm.post(
                url(tenant_a, f"/{g.id}/anonymize"), {"reason": "Guest request"}, format="json"
            ).status_code
            == 204
        )
    finally:
        registry._providers.pop("test_provider", None)
    g.refresh_from_db()
    assert g.email == "" and g.first_name == "Deleted" and g.anonymized_at
    assert g.visits.get().spend == 1234  # financial history kept
    assert seen == [g.id]
    assert AuditEntry.objects.filter(action="guests.anonymized", object_id=str(g.id)).exists()
    assert AuditEntry.objects.filter(action="guests.data_exported", object_id=str(g.id)).exists()
    assert gm.get(url(tenant_a, f"/{g.id}")).status_code == 404


def test_cross_org_guest_is_404(tenant_a, tenant_b, client_for) -> None:
    g = Guest.objects.create(organization=tenant_a.org, first_name="Ed")
    client = client_for(tenant_b.user("owner"))
    assert client.get(url(tenant_b, f"/{g.id}")).status_code == 404
    assert client.post(url(tenant_b, f"/{g.id}/anonymize")).status_code == 404
    assert client.get(url(tenant_b), {"q": "Ed"}).json() == []
