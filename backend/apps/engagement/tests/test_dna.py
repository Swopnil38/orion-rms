"""GST-02 Guest DNA: derived profile, consented data only."""

from __future__ import annotations

import pytest
from freezegun import freeze_time

from apps.engagement import selectors, services
from apps.menu.tests.factories import make_menu

from .factories import closed_check_for, make_guest, utc, visit

pytestmark = pytest.mark.django_db


def test_gst02_dna_merges_visits_spend_loyalty_and_preferences(
    tenant_a, client_for, django_capture_on_commit_callbacks
) -> None:
    menu = make_menu(tenant_a)
    guest = make_guest(tenant_a, allergies=["nuts"], tags=["vip"])
    for day, spend in ((1, 4000), (15, 6000), (29, 8000)):
        visit(guest, tenant_a, utc(2026, 9, day, 19), spend=spend)
    closed_check_for(tenant_a, menu, guest, django_capture_on_commit_callbacks)
    services.adjust_points(
        organization=tenant_a.org,
        guest_id=guest.id,
        points=40,
        reason="x",
        actor=tenant_a.user("gm"),
    )
    with freeze_time("2026-10-05T12:00:00Z"):
        client = client_for(tenant_a.user("host"))
        r = client.get(f"/api/v1/locations/{tenant_a.location.id}/guests/{guest.id}/dna")
    assert r.status_code == 200, r.content
    dna = r.json()
    # three recorded visits plus the closed check (973 with tax)
    assert dna["visit_count"] == 4
    assert dna["lifetime_spend"]["amount"] == 18_973
    assert dna["average_spend"]["amount"] == 18_973 // 4
    assert dna["allergies"] == ["nuts"] and dna["tags"] == ["vip"]
    assert dna["loyalty"]["tier"] == "Bronze" and dna["loyalty"]["balance"] == 48
    prefs = dna["preferences"]
    assert {i["name"] for i in prefs["favorite_items"]} == {"Fries", "Soda"}
    assert prefs["preferred_server"] == tenant_a.user("server").full_name
    assert prefs["preferred_location"] == tenant_a.location.name
    assert dna["consent"] == {"marketing": True}


def test_gst02_without_marketing_consent_only_operational_facts_are_derived(
    tenant_a, client_for, django_capture_on_commit_callbacks
) -> None:
    menu = make_menu(tenant_a)
    guest = make_guest(tenant_a, marketing_consent=False, allergies=["milk"])
    for day in (1, 15, 29):
        visit(guest, tenant_a, utc(2026, 8, day, 19))
    closed_check_for(tenant_a, menu, guest, django_capture_on_commit_callbacks)
    dna = (
        client_for(tenant_a.user("server"))
        .get(f"/api/v1/locations/{tenant_a.location.id}/guests/{guest.id}/dna")
        .json()
    )
    assert dna["allergies"] == ["milk"]  # service safety information stays visible to staff
    assert dna["visit_count"] == 4
    assert dna["preferences"] is None and dna["churn"] is None
    assert dna["consent"] == {"marketing": False}


def test_gst02_dna_permission_and_anonymized_guest(tenant_a, client_for) -> None:
    guest = make_guest(tenant_a)
    url = f"/api/v1/locations/{tenant_a.location.id}/guests/{guest.id}/dna"
    assert client_for(tenant_a.user("cook")).get(url).status_code == 403
    from apps.guests import services as guest_services

    guest_services.anonymize(guest=guest, actor=tenant_a.user("gm"))
    assert client_for(tenant_a.user("gm")).get(url).status_code == 404


def test_gst02_dna_query_count_is_bounded(tenant_a, django_assert_max_num_queries) -> None:
    guest = make_guest(tenant_a)
    for day in range(1, 12):
        visit(guest, tenant_a, utc(2026, 9, day, 19))
    from apps.guests import selectors as guest_selectors

    g = guest_selectors.get_guest(tenant_a.org, guest.id)
    with django_assert_max_num_queries(12):
        dna = selectors.guest_dna(tenant_a.org, g, utc(2026, 10, 5))
    assert dna["average_days_between_visits"] == 1.0
    assert dna["visits_per_month"] == 3.7  # 11 visits in the last 90 days
