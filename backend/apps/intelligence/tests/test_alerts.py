"""PLT-07 alerts feed and the recommendation lifecycle (Architecture §7.5)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts import permissions as perms
from apps.audit.models import AuditEntry
from apps.core import errors
from apps.intelligence import selectors, services
from apps.intelligence.models import RecommendationStatus
from apps.inventory.models import PurchaseOrder
from apps.inventory.tests.factories import make_kitchen

pytestmark = pytest.mark.django_db


def make(tenant, key="k1", **kw):  # type: ignore[no-untyped-def]
    fields = {
        "location": tenant.location,
        "domain": "vault",
        "kind": "vault.test",
        "title": "Something to look at",
        "explanation": "Because of numbers.",
        "view_permission": perms.REPORTS_VIEW,
        "dedupe_key": key,
        "model_version": "test-v1",
    }
    fields.update(kw)
    return services.recommend(**fields)


def base(tenant):  # type: ignore[no-untyped-def]
    return f"/api/v1/locations/{tenant.location.id}/alerts"


def test_plt07_recommend_dedupes_and_never_reopens_a_decision(tenant_a) -> None:
    rec = make(tenant_a, severity="warning")
    again = make(tenant_a, title="Updated numbers")
    assert again is not None and again.id == rec.id and again.title == "Updated numbers"
    services.dismiss(recommendation=rec, actor=tenant_a.user("gm"), feedback="Known")
    assert make(tenant_a) is None
    rec.refresh_from_db()
    assert rec.status == RecommendationStatus.DISMISSED and rec.feedback == "Known"
    assert AuditEntry.objects.filter(action="intelligence.dismissed", object_id=str(rec.id))


def test_plt07_feed_only_shows_what_the_viewer_may_see(tenant_a, client_for) -> None:
    make(tenant_a, "money")
    make(tenant_a, "stock", view_permission=perms.INVENTORY_VIEW)
    gm = client_for(tenant_a.user("gm")).get(base(tenant_a)).json()
    assert len(gm["results"]) == 2
    chef = client_for(tenant_a.user("chef")).get(base(tenant_a)).json()
    assert [r["title"] for r in chef["results"]] == ["Something to look at"]
    assert len(chef["results"]) == 1  # the chef cannot see the money alert
    hidden = selectors.recommendations(tenant_a.location).get(dedupe_key="money")
    r = client_for(tenant_a.user("chef")).get(f"{base(tenant_a)}/{hidden.id}")
    assert r.status_code == 404
    assert client_for(tenant_a.user("server")).get(base(tenant_a)).status_code == 403
    summary = client_for(tenant_a.user("gm")).get(f"{base(tenant_a)}/summary").json()
    assert summary == {"open": 2, "critical": 0}


def test_plt07_alerts_are_tenant_isolated(tenant_a, tenant_b, client_for) -> None:
    rec = make(tenant_b)
    gm = client_for(tenant_a.user("gm"))
    assert gm.get(f"{base(tenant_a)}/{rec.id}").status_code == 404
    assert gm.get(base(tenant_b)).status_code in (403, 404)


def test_plt07_snooze_hides_until_time(tenant_a, client_for) -> None:
    rec = make(tenant_a)
    gm = client_for(tenant_a.user("gm"))
    until = (timezone.now() + timedelta(hours=2)).isoformat()
    r = gm.post(
        f"{base(tenant_a)}/{rec.id}/snooze",
        {"until": until},
        format="json",
        HTTP_IDEMPOTENCY_KEY="snooze-1",
    )
    assert r.status_code == 200 and r.json()["status"] == "snoozed"
    assert gm.get(base(tenant_a)).json()["results"] == []
    past = (timezone.now() - timedelta(minutes=1)).isoformat()
    bad = gm.post(
        f"{base(tenant_a)}/{rec.id}/snooze",
        {"until": past},
        format="json",
        HTTP_IDEMPOTENCY_KEY="snooze-2",
    )
    assert bad.status_code == 400


def test_plt07_information_alerts_cannot_be_approved(tenant_a) -> None:
    rec = make(tenant_a)
    with pytest.raises(errors.BusinessRuleViolation):
        services.approve(recommendation=rec, actor=tenant_a.user("gm"))


def test_plt07_expired_alerts_leave_the_feed(tenant_a) -> None:
    make(tenant_a, expires_at=timezone.now() + timedelta(minutes=5))
    assert selectors.feed(tenant_a.location, {perms.REPORTS_VIEW}).count() == 1
    assert services.expire_due(now=timezone.now() + timedelta(minutes=10)) == 1
    assert selectors.feed(tenant_a.location, {perms.REPORTS_VIEW}).count() == 0


def _po_rec(tenant, kitchen):  # type: ignore[no-untyped-def]
    return make(
        tenant,
        "po",
        domain="atlas",
        kind="atlas.purchase_order",
        view_permission=perms.INVENTORY_VIEW,
        payload={
            "supplier_id": str(kitchen.supplier.id),
            "lines": [{"ingredient_id": str(kitchen.beef.id), "quantity": "5000", "unit_price": 1}],
        },
    )


def test_ai_approving_a_suggestion_runs_the_domain_as_the_approver(tenant_a, client_for) -> None:
    kitchen = make_kitchen(tenant_a)
    rec = _po_rec(tenant_a, kitchen)
    cook = client_for(tenant_a.user("cook"))  # can see inventory, cannot buy
    r = cook.post(
        f"{base(tenant_a)}/{rec.id}/approve", {}, format="json", HTTP_IDEMPOTENCY_KEY="a-1"
    )
    assert r.status_code in (403, 404)
    gm = client_for(tenant_a.user("gm"))
    r = gm.post(
        f"{base(tenant_a)}/{rec.id}/approve",
        {"payload": {**rec.payload, "lines": [{**rec.payload["lines"][0], "quantity": "2500"}]}},
        format="json",
        HTTP_IDEMPOTENCY_KEY="a-2",
    )
    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["status"] == "approved"
    po = PurchaseOrder.objects.get(pk=body["result"]["purchase_order_id"])
    assert po.status == "draft" and po.created_by == tenant_a.user("gm")
    assert po.lines.get().quantity == Decimal(2500)
    again = gm.post(
        f"{base(tenant_a)}/{rec.id}/approve", {}, format="json", HTTP_IDEMPOTENCY_KEY="a-3"
    )
    assert again.status_code == 409
    assert PurchaseOrder.objects.filter(location=tenant_a.location).count() == 1


def test_inv06_low_stock_event_raises_an_alert(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    from apps.inventory import services as inventory

    kitchen = make_kitchen(tenant_a)
    inventory.set_stock_settings(
        ingredient=kitchen.bun,
        location=tenant_a.location,
        data={"par_level": Decimal(50), "reorder_point": Decimal(10)},
    )
    inventory.receive(
        location=tenant_a.location,
        lines=[{"ingredient_id": kitchen.bun.id, "quantity": Decimal(12), "unit_price": 50}],
    )
    with django_capture_on_commit_callbacks(execute=True):
        inventory.log_waste(
            location=tenant_a.location,
            reason="spoiled",
            quantity=Decimal(5),
            ingredient_id=kitchen.bun.id,
        )
    feed = selectors.feed(tenant_a.location, {perms.INVENTORY_VIEW})
    assert [r.kind for r in feed] == ["inventory.low_stock"]
