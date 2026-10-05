"""AI-SAGE: menu engineering, price suggestions, margin erosion, description drafts (MNU-06)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from freezegun import freeze_time

from apps.audit.models import AuditEntry
from apps.integrations import llm
from apps.intelligence import selectors, services
from apps.intelligence.models import RecommendationStatus
from apps.intelligence.sage import engineering as sage
from apps.intelligence.tests.factories import sold
from apps.inventory import services as inventory
from apps.inventory.tests.factories import stock_up
from apps.menu import selectors as menu_selectors
from apps.menu import services as menu
from apps.menu.tests.factories import DemoMenu, make_menu

pytestmark = pytest.mark.django_db

DAY = date(2026, 10, 5)
SOLD_ON = date(2026, 10, 1)
ALL = {"menu.price_approve", "reports.food_cost", "menu.edit"}


def dish(
    tenant: Any,
    m: DemoMenu,
    name: str,
    price: int,
    cost: int,
    *,
    grams: int = 100,
    stock: bool = True,
) -> Any:
    """A menu item whose plate cost is ``cost`` cents (one ingredient, ``grams`` per plate)."""
    item = menu.create_item(
        organization=tenant.org,
        data={"category_id": m.category.id, "name": name, "price": price, "course": "main"},
    )
    ing = inventory.save_ingredient(
        organization=tenant.org, data={"name": f"{name} stuff", "base_unit": "g"}
    )
    inventory.save_recipe(
        organization=tenant.org,
        item_id=item.id,
        lines=[{"ingredient_id": ing.id, "quantity": Decimal(grams)}],
    )
    if stock:
        stock_up(tenant, ing, 100_000, cost // grams)
    item.ingredient = ing
    return item


def engineered_menu(tenant: Any) -> dict[str, Any]:
    """Four dishes, one per quadrant (28-day sales: 40, 40, 5, 5)."""
    m = make_menu(tenant)
    items = {
        "star": dish(tenant, m, "Ribeye", 2000, 500),
        "plow": dish(tenant, m, "Pasta", 1000, 500),
        "puzzle": dish(tenant, m, "Lamb", 2500, 500),
        "dog": dish(tenant, m, "Salad", 800, 500),
    }
    for key, units in (("star", 40), ("plow", 40), ("puzzle", 5), ("dog", 5)):
        sold(tenant, SOLD_ON, 19, covers=2, items=[(items[key], units)])
    items["menu"] = m
    return items


def url(tenant: Any, path: str) -> str:
    return f"/api/v1/locations/{tenant.location.id}/{path}"


def test_mnu06_matrix_classifies_stars_plowhorses_puzzles_and_dogs(tenant_a) -> None:
    items = engineered_menu(tenant_a)
    matrix = sage.build_matrix(tenant_a.location, DAY)
    by_name = {r.name: r for r in matrix.rows}
    assert by_name["Ribeye"].quadrant == "star"
    assert by_name["Pasta"].quadrant == "plowhorse"
    assert by_name["Lamb"].quadrant == "puzzle"
    assert by_name["Salad"].quadrant == "dog"
    pasta = by_name["Pasta"]
    assert (pasta.units, pasta.price, pasta.plate_cost, pasta.margin) == (40, 1000, 500, 500)
    assert pasta.food_cost_bp == 5000 and pasta.mix_bp == 4444
    assert matrix.total_units == 90 and matrix.margin_threshold == 1017
    assert items["menu"].burger.id in [u["item_id"] for u in matrix.unclassified]  # no recipe


def test_mnu06_matrix_ignores_open_voided_and_old_sales_and_waits_for_data(tenant_a) -> None:
    m = make_menu(tenant_a)
    item = dish(tenant_a, m, "Ribeye", 2000, 500)
    sold(tenant_a, SOLD_ON, 19, covers=2, items=[(item, 49)])
    sold(tenant_a, SOLD_ON, 20, covers=2, items=[(item, 30)], status="open")
    sold(tenant_a, date(2026, 8, 1), 19, covers=2, items=[(item, 30)])  # outside 28 days
    matrix = sage.build_matrix(tenant_a.location, DAY)
    assert matrix.total_units == 49 and "Not enough sales" in matrix.message
    assert matrix.rows[0].quadrant == ""


def test_mnu06_matrix_endpoint_permissions_and_shape(tenant_a, client_for) -> None:
    engineered_menu(tenant_a)
    with freeze_time("2026-10-05 15:00:00"):
        chef = client_for(tenant_a.user("chef"))
        r = chef.get(url(tenant_a, "menu/engineering"))
        denied = client_for(tenant_a.user("server")).get(url(tenant_a, "menu/engineering"))
    assert r.status_code == 200, r.json()
    body = r.json()
    row = next(x for x in body["rows"] if x["name"] == "Pasta")
    assert row["quadrant"] == "plowhorse" and row["plate_cost"] == {
        "amount": 500,
        "currency": "USD",
    }
    assert denied.status_code == 403


def test_mnu06_price_rule_is_bounded_and_rounded_to_a_quarter() -> None:
    assert sage.suggest_price(1000, 500) == 1075  # wants 1667, capped at +8% = 1080, step 25
    assert sage.suggest_price(1000, 290) is None  # already under 30% food cost
    assert sage.suggest_price(2000, 601) is None  # +1.25% is not worth a menu change
    assert sage.suggest_price(1000, 320) == 1075  # wants 1067, next quarter is 1075
    assert sage.suggest_price(0, 100) is None
    for price in (500, 1295, 4000):
        new = sage.suggest_price(price, price)  # absurd cost: still capped
        assert new is not None and new <= price + price * sage.MAX_RISE_BP // 10_000
        assert new % sage.PRICE_STEP == 0


def test_mnu06_price_projection_uses_integer_money() -> None:
    p = sage.price_projection(40, 1000, 1075, 500)
    assert p["margin_change_flat"] == 3000  # 40 plates x 75c
    assert p["rise_bp"] == 750 and p["lost_units_cautious"] == 3
    assert p["margin_change_cautious"] == (575 * 37) - (500 * 40)


def test_mnu06_price_suggestion_explains_itself_with_numbers(tenant_a) -> None:
    items = engineered_menu(tenant_a)
    assert sage.generate(tenant_a.location, DAY) == 1
    rec = selectors.recommendations(tenant_a.location).get(kind="sage.price_change")
    assert rec.domain == "sage" and rec.model_version == sage.MODEL_VERSION
    assert rec.view_permission == "menu.price_approve" and rec.status == "open"
    assert rec.payload == {
        "item_id": str(items["plow"].id),
        "current_price": 1000,
        "new_price": 1075,
    }
    for fragment in ("40 sold", "50.0%", "$5.00", "30.0%", "8.0%", "$10.75", "$30.00"):
        assert fragment in rec.explanation, fragment
    assert rec.evidence["projection"]["margin_change_flat"] == 3000
    sage.generate(tenant_a.location, DAY)  # a re-run refreshes, never duplicates
    assert (
        selectors.recommendations(tenant_a.location).filter(kind="sage.price_change").count() == 1
    )


def test_mnu06_approving_a_price_change_calls_menu_as_the_approver_and_is_audited(
    tenant_a, client_for
) -> None:
    items = engineered_menu(tenant_a)
    sage.generate(tenant_a.location, DAY)
    rec = selectors.recommendations(tenant_a.location).get(kind="sage.price_change")
    path = url(tenant_a, f"alerts/{rec.id}/approve")
    chef = client_for(tenant_a.user("chef"))  # may edit menus but not approve prices
    assert chef.post(path, {}, format="json", HTTP_IDEMPOTENCY_KEY="c-1").status_code == 404
    gm = client_for(tenant_a.user("gm"))
    r = gm.post(path, {}, format="json", HTTP_IDEMPOTENCY_KEY="g-1")
    assert r.status_code == 200, r.json()
    assert r.json()["result"] == {
        "item_id": str(items["plow"].id),
        "old_price": 1000,
        "new_price": 1075,
    }
    settings = menu_selectors.item_settings_for_location(tenant_a.location)[items["plow"].id]
    assert settings.price_override == 1075
    items["plow"].refresh_from_db()
    assert items["plow"].price == 1000  # base price untouched: this location only
    audit = AuditEntry.objects.get(action="menu.price_changed", object_id=str(items["plow"].id))
    assert audit.actor_id == tenant_a.user("gm").id
    assert audit.after == {"price_override": 1075}
    assert AuditEntry.objects.filter(action="intelligence.approved", object_id=str(rec.id))
    again = gm.post(path, {}, format="json", HTTP_IDEMPOTENCY_KEY="g-2")
    assert again.status_code == 409  # replay does not change the price twice


def test_mnu06_approver_may_edit_the_price_only_within_the_bound(tenant_a, client_for) -> None:
    items = engineered_menu(tenant_a)
    sage.generate(tenant_a.location, DAY)
    rec = selectors.recommendations(tenant_a.location).get(kind="sage.price_change")
    gm = client_for(tenant_a.user("owner"))
    path = url(tenant_a, f"alerts/{rec.id}/approve")
    for bad in (1081, 1000, 500, 2000, "1075", True):
        r = gm.post(
            path, {"payload": {"new_price": bad}}, format="json", HTTP_IDEMPOTENCY_KEY=f"b-{bad}"
        )
        assert r.status_code == 400, (bad, r.json())
    assert menu_selectors.item_settings_for_location(tenant_a.location) == {}
    r = gm.post(path, {"payload": {"new_price": 1050}}, format="json", HTTP_IDEMPOTENCY_KEY="ok")
    assert r.status_code == 200
    settings = menu_selectors.item_settings_for_location(tenant_a.location)[items["plow"].id]
    assert settings.price_override == 1050


def test_mnu06_a_stale_price_cannot_be_approved(tenant_a, client_for) -> None:
    items = engineered_menu(tenant_a)
    sage.generate(tenant_a.location, DAY)
    rec = selectors.recommendations(tenant_a.location).get(kind="sage.price_change")
    menu.set_location_price(item=items["plow"], location=tenant_a.location, price=1040)
    r = client_for(tenant_a.user("gm")).post(
        url(tenant_a, f"alerts/{rec.id}/approve"), {}, format="json", HTTP_IDEMPOTENCY_KEY="s-1"
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_price"


def test_mnu06_a_resolved_suggestion_expires_on_the_next_run(tenant_a) -> None:
    items = engineered_menu(tenant_a)
    sage.generate(tenant_a.location, DAY)
    menu.update_item(item=items["plow"], data={"price": 1700})  # now on target
    sage.generate(tenant_a.location, DAY)
    rec = selectors.recommendations(tenant_a.location).get(kind="sage.price_change")
    assert rec.status == RecommendationStatus.EXPIRED


def test_mnu06_margin_erosion_alert_when_ingredient_cost_drifts(tenant_a) -> None:
    m = make_menu(tenant_a)
    item = dish(tenant_a, m, "Ribeye", 2000, 500, grams=200, stock=False)
    ing = item.ingredient
    with freeze_time("2026-08-01 10:00:00"):
        stock_up(tenant_a, ing, 5000, 3)
    with freeze_time("2026-09-30 10:00:00"):
        stock_up(tenant_a, ing, 5000, 4)  # +33%
    assert sage.margin_erosion_alerts(tenant_a.location, DAY) == 1
    rec = selectors.recommendations(tenant_a.location).get(kind="sage.margin_erosion")
    assert rec.severity == "warning" and rec.view_permission == "reports.food_cost"
    assert rec.payload == {}  # information only
    assert "33.3%" in rec.explanation and "Ribeye +$2.00 a plate" in rec.explanation
    assert rec.evidence["affected"][0]["plate_cost_increase"] == 200
    sage.margin_erosion_alerts(tenant_a.location, DAY)
    assert (
        selectors.recommendations(tenant_a.location).filter(kind="sage.margin_erosion").count() == 1
    )


def test_mnu06_no_margin_alert_for_small_drift_or_new_ingredients(tenant_a) -> None:
    m = make_menu(tenant_a)
    item = dish(tenant_a, m, "Ribeye", 2000, 500, grams=200, stock=False)
    with freeze_time("2026-08-01 10:00:00"):
        stock_up(tenant_a, item.ingredient, 5000, 100)
    with freeze_time("2026-09-30 10:00:00"):
        stock_up(tenant_a, item.ingredient, 5000, 104)  # +4%
        other = dish(tenant_a, m, "Soup", 900, 300, stock=False)
        stock_up(tenant_a, other.ingredient, 100, 9)  # no history to compare with
    assert sage.margin_erosion_alerts(tenant_a.location, DAY) == 0


def test_mnu06_margin_erosion_cannot_be_approved(tenant_a, client_for) -> None:
    m = make_menu(tenant_a)
    item = dish(tenant_a, m, "Ribeye", 2000, 500, grams=200, stock=False)
    with freeze_time("2026-08-01 10:00:00"):
        stock_up(tenant_a, item.ingredient, 5000, 3)
    with freeze_time("2026-09-30 10:00:00"):
        stock_up(tenant_a, item.ingredient, 5000, 4)
    sage.margin_erosion_alerts(tenant_a.location, DAY)
    rec = selectors.recommendations(tenant_a.location).get(kind="sage.margin_erosion")
    r = client_for(tenant_a.user("chef")).post(
        url(tenant_a, f"alerts/{rec.id}/approve"), {}, format="json", HTTP_IDEMPOTENCY_KEY="e-1"
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_actionable"


# --- Description rewrite drafts ----------------------------------------------------------------


@pytest.fixture
def fake_llm():  # type: ignore[no-untyped-def]
    fake = llm.fake_llm()
    fake.reset()
    yield fake
    fake.reset()


def test_mnu06_description_draft_is_a_recommendation_and_changes_nothing(
    tenant_a, client_for, fake_llm
) -> None:
    from apps.integrations.llm import fake

    m = make_menu(tenant_a)
    fake_llm.script(fake.text('  "Flame-grilled beef on a toasted brioche bun."  '))
    chef = client_for(tenant_a.user("chef"))
    r = chef.post(url(tenant_a, f"menu/items/{m.burger.id}/description-draft"), {}, format="json")
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["kind"] == "sage.description" and body["status"] == "open"
    assert body["payload"]["description"] == "Flame-grilled beef on a toasted brioche bun."
    m.burger.refresh_from_db()
    assert m.burger.description == ""  # drafts only: nothing written by the model
    call = fake_llm.calls[0]
    assert call["tools"] == [] and "Burger" in call["messages"][0]["content"]
    assert call["system"].count("untrusted") == 1


def test_mnu06_approving_a_description_updates_the_item_as_the_approver(
    tenant_a, client_for, fake_llm
) -> None:
    from apps.integrations.llm import fake

    m = make_menu(tenant_a)
    fake_llm.script(fake.text("A juicy burger."))
    chef = client_for(tenant_a.user("chef"))
    rec_id = chef.post(
        url(tenant_a, f"menu/items/{m.burger.id}/description-draft"), {}, format="json"
    ).json()["id"]
    path = url(tenant_a, f"alerts/{rec_id}/approve")
    server = client_for(tenant_a.user("server"))
    assert server.post(path, {}, format="json", HTTP_IDEMPOTENCY_KEY="d-0").status_code in (
        403,
        404,
    )
    r = chef.post(
        path,
        {"payload": {"description": "A juicy, flame-grilled burger."}},
        format="json",
        HTTP_IDEMPOTENCY_KEY="d-1",
    )
    assert r.status_code == 200, r.json()
    m.burger.refresh_from_db()
    assert m.burger.description == "A juicy, flame-grilled burger."
    entry = AuditEntry.objects.get(action="intelligence.approved", object_id=rec_id)
    assert entry.actor_id == tenant_a.user("chef").id
    second = chef.post(
        url(tenant_a, f"menu/items/{m.burger.id}/description-draft"), {}, format="json"
    ).json()["id"]
    blank = chef.post(
        url(tenant_a, f"alerts/{second}/approve"),
        {"payload": {"description": "   "}},
        format="json",
        HTTP_IDEMPOTENCY_KEY="d-2",
    )
    assert blank.status_code == 400


def test_mnu06_description_draft_survives_an_llm_outage_politely(
    tenant_a, client_for, fake_llm
) -> None:
    m = make_menu(tenant_a)
    fake_llm.script(llm.LLMTimeout("slow"))
    r = client_for(tenant_a.user("chef")).post(
        url(tenant_a, f"menu/items/{m.burger.id}/description-draft"), {}, format="json"
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "llm_unavailable"
    assert not selectors.recommendations(tenant_a.location).exists()


def test_mnu06_description_draft_permissions_and_tenant_isolation(
    tenant_a, tenant_b, client_for, fake_llm
) -> None:
    m = make_menu(tenant_a)
    path = url(tenant_a, f"menu/items/{m.burger.id}/description-draft")
    assert client_for(tenant_a.user("server")).post(path, {}, format="json").status_code == 403
    other = client_for(tenant_b.user("gm"))
    assert other.post(path, {}, format="json").status_code in (403, 404)
    mine_in_b = url(tenant_b, f"menu/items/{m.burger.id}/description-draft")
    assert other.post(mine_in_b, {}, format="json").status_code == 404  # item is not B's
    assert fake_llm.calls == []


def test_mnu06_approvals_are_recorded_by_the_service_layer(tenant_a) -> None:
    """Executors run through services.approve (permission + audit), not the view."""
    items = engineered_menu(tenant_a)
    sage.generate(tenant_a.location, DAY)
    rec = selectors.recommendations(tenant_a.location).get(kind="sage.price_change")
    approved = services.approve(recommendation=rec, actor=tenant_a.user("gm"))
    assert approved.status == RecommendationStatus.APPROVED and approved.result["new_price"] == 1075
    assert items["plow"].id
