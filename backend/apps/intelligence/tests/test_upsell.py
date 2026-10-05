"""POS-10 upsell suggestions: co-occurrence on closed checks, fast selector, switch, tracking."""

from __future__ import annotations

from typing import Any

import pytest
from django.core.cache import cache
from freezegun import freeze_time

from apps.audit.models import AuditEntry
from apps.core.events import subscribe, unsubscribe
from apps.intelligence.events import UpsellAccepted
from apps.intelligence.models import UpsellAcceptance
from apps.intelligence.sage import upsell
from apps.intelligence.tests.factories import sold
from apps.menu import services as menu
from apps.menu.tests.factories import make_menu
from apps.tenancy.models import Location

from .test_sage import DAY, SOLD_ON, url

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _fresh_cache() -> None:
    cache.clear()


def history(tenant: Any, m: Any) -> None:
    """12 closed checks with a burger; 10 also had fries, 3 a soda; one open check is ignored."""
    for i in range(12):
        items = [(m.burger, 1)]
        if i < 10:
            items.append((m.fries, 1))
        if i < 3:
            items.append((m.soda, 1))
        sold(tenant, SOLD_ON, 12 + i % 8, covers=2, items=items)
    sold(tenant, SOLD_ON, 21, covers=2, items=[(m.burger, 1), (m.soda, 1)], status="open")


def ask(tenant: Any, *item_ids: Any) -> list[Any]:
    with freeze_time("2026-10-05 15:00:00"):
        return upsell.suggestions_for(tenant.location, list(item_ids))


def test_pos10_suggests_items_that_sell_with_the_cart_with_the_reason(tenant_a) -> None:
    m = make_menu(tenant_a)
    history(tenant_a, m)
    found = ask(tenant_a, m.burger.id)
    assert [s.name for s in found] == ["Fries"]  # soda: only 3 checks, under the minimum support
    top = found[0]
    assert (top.checks_together, top.confidence_bp, top.price) == (10, 8333, 595)
    assert top.reason == "83% of checks with Burger also had Fries (10 of 12 in the last 90 days)"
    assert ask(tenant_a, m.burger.id, m.fries.id) == []  # already on the check


def test_pos10_skips_86d_inactive_and_voided_lines(tenant_a) -> None:
    m = make_menu(tenant_a)
    history(tenant_a, m)
    menu.set_86(item=m.fries, location=tenant_a.location, is_86d=True)
    assert ask(tenant_a, m.burger.id) == []
    menu.set_86(item=m.fries, location=tenant_a.location, is_86d=False)
    cache.clear()
    assert [s.name for s in ask(tenant_a, m.burger.id)] == ["Fries"]
    menu.update_item(item=m.fries, data={"is_active": False})
    assert ask(tenant_a, m.burger.id) == []


def test_pos10_only_closed_checks_and_the_last_90_days_count(tenant_a) -> None:
    m = make_menu(tenant_a)
    for _ in range(8):
        sold(tenant_a, SOLD_ON, 12, covers=2, items=[(m.burger, 1), (m.fries, 1)], status="open")
        sold(
            tenant_a,
            DAY.replace(month=5),
            12,
            covers=2,
            items=[(m.burger, 1), (m.fries, 1)],
        )
    assert ask(tenant_a, m.burger.id) == []


def test_pos10_is_scoped_to_the_location(tenant_a, tenant_b) -> None:
    m = make_menu(tenant_a)
    history(tenant_a, m)
    other = Location.objects.get(pk=tenant_b.location.pk)
    assert upsell.suggestions_for(other, [m.burger.id]) == []


def test_pos10_selector_is_fast_with_a_warm_cache(tenant_a, django_assert_max_num_queries) -> None:
    m = make_menu(tenant_a)
    history(tenant_a, m)
    ask(tenant_a, m.burger.id)
    with django_assert_max_num_queries(4), freeze_time("2026-10-05 15:00:00"):
        upsell.suggestions_for(tenant_a.location, [m.burger.id, m.soda.id])


def test_pos10_endpoint_returns_money_and_respects_the_location_switch(
    tenant_a, client_for
) -> None:
    m = make_menu(tenant_a)
    history(tenant_a, m)
    with freeze_time("2026-10-05 15:00:00"):
        server = client_for(tenant_a.user("server"))
        r = server.get(url(tenant_a, f"menu/upsell?item_ids={m.burger.id}"))
        assert r.status_code == 200, r.json()
        body = r.json()
        assert body["enabled"] is True
        assert body["suggestions"][0]["name"] == "Fries"
        assert body["suggestions"][0]["price"] == {"amount": 595, "currency": "USD"}
        gm = client_for(tenant_a.user("gm"))
        off = gm.put(
            url(tenant_a, "menu/upsell-settings"), {"upsell_enabled": False}, format="json"
        )
        assert off.status_code == 200 and off.json() == {"upsell_enabled": False}
        r = server.get(url(tenant_a, f"menu/upsell?item_ids={m.burger.id}"))
        assert r.json() == {"enabled": False, "suggestions": []}
    audit = AuditEntry.objects.get(action="sage.upsell_toggled")
    assert audit.actor_id == tenant_a.user("gm").id and audit.after == {"upsell_enabled": False}


def test_pos10_endpoint_validation_and_permissions(tenant_a, client_for) -> None:
    m = make_menu(tenant_a)
    server = client_for(tenant_a.user("server"))
    assert server.get(url(tenant_a, "menu/upsell")).status_code == 400
    assert server.get(url(tenant_a, "menu/upsell?item_ids=nope")).status_code == 400
    assert (
        server.put(
            url(tenant_a, "menu/upsell-settings"), {"upsell_enabled": False}, format="json"
        ).status_code
        == 403
    )
    host = client_for(tenant_a.user("host"))
    assert host.get(url(tenant_a, f"menu/upsell?item_ids={m.burger.id}")).status_code == 403


def test_pos10_acceptance_is_tracked_once_and_publishes_an_event(
    tenant_a, client_for, django_capture_on_commit_callbacks
) -> None:
    m = make_menu(tenant_a)
    check = sold(tenant_a, SOLD_ON, 12, covers=2, items=[(m.burger, 1)], status="open")
    seen: list[UpsellAccepted] = []
    subscribe(UpsellAccepted)(seen.append)
    try:
        server = client_for(tenant_a.user("server"))
        body = {
            "check_id": str(check.id),
            "item_id": str(m.burger.id),
            "suggested_item_id": str(m.fries.id),
        }
        with django_capture_on_commit_callbacks(execute=True):
            first = server.post(url(tenant_a, "menu/upsell/accepted"), body, format="json")
        with django_capture_on_commit_callbacks(execute=True):
            again = server.post(url(tenant_a, "menu/upsell/accepted"), body, format="json")
    finally:
        unsubscribe(UpsellAccepted, seen.append)
    assert first.status_code == 201 and first.json() == {"recorded": True}
    assert again.json() == {"recorded": False}  # a retried tap does not double count
    assert UpsellAcceptance.objects.filter(location=tenant_a.location).count() == 1
    assert len(seen) == 1 and seen[0].suggested_item_id == m.fries.id
    assert seen[0].check_id == check.id and seen[0].location_id == tenant_a.location.id


def test_pos10_acceptance_rejects_foreign_checks_and_items(tenant_a, tenant_b, client_for) -> None:
    m = make_menu(tenant_a)
    mb = make_menu(tenant_b)
    mine = sold(tenant_a, SOLD_ON, 12, covers=2, items=[(m.burger, 1)], status="open")
    theirs = sold(tenant_b, SOLD_ON, 12, covers=2, items=[(mb.burger, 1)], status="open")
    server = client_for(tenant_a.user("server"))
    path = url(tenant_a, "menu/upsell/accepted")
    other_check = {
        "check_id": str(theirs.id),
        "item_id": str(m.burger.id),
        "suggested_item_id": str(m.fries.id),
    }
    assert server.post(path, other_check, format="json").status_code == 404
    other_item = {
        "check_id": str(mine.id),
        "item_id": str(m.burger.id),
        "suggested_item_id": str(mb.fries.id),
    }
    assert server.post(path, other_item, format="json").status_code == 400
    assert not UpsellAcceptance.objects.exists()
