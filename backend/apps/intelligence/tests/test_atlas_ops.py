"""ATLAS prep list (KDS-06 R2) and suggested purchase orders (INV-08)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from freezegun import freeze_time

from apps.accounts import permissions as perms
from apps.core import errors
from apps.intelligence import atlas, services
from apps.intelligence.models import Forecast, Recommendation
from apps.inventory import selectors as inventory
from apps.inventory import services as inv
from apps.inventory.models import PrepTask, PurchaseOrder
from apps.inventory.tests.factories import make_kitchen, stock_up

from .factories import forecast

pytestmark = pytest.mark.django_db

DAY = date(2026, 10, 6)


@pytest.fixture(autouse=True)
def _clock():  # type: ignore[no-untyped-def]
    """Suggestions expire a day or so after the business day they cover; pin the clock to it."""
    with freeze_time("2026-10-06 12:00:00"):
        yield


def with_prep(tenant, kitchen):  # type: ignore[no-untyped-def]
    """A house burger sauce (batch of 1000 g) used by the burger at 30 g a portion."""
    sauce = inv.save_ingredient(
        organization=tenant.org, data={"name": "House sauce", "base_unit": "g", "is_prep": True}
    )
    inv.save_recipe(
        organization=tenant.org,
        prep_ingredient_id=sauce.id,
        yield_quantity=Decimal(1000),
        lines=[{"ingredient_id": kitchen.onion.id, "quantity": Decimal(400)}],
    )
    inv.save_recipe(
        organization=tenant.org,
        item_id=kitchen.menu.burger.id,
        lines=[
            {"ingredient_id": kitchen.beef.id, "quantity": Decimal(180)},
            {"ingredient_id": sauce.id, "quantity": Decimal(30)},
        ],
    )
    inv.set_stock_settings(ingredient=sauce, location=tenant.location, data={"par_level": 0})
    return sauce


def test_kds06_prep_list_from_forecast_rounds_up_to_whole_batches(tenant_a) -> None:
    kitchen = make_kitchen(tenant_a)
    sauce = with_prep(tenant_a, kitchen)
    forecast(tenant_a, "item", DAY, 50, subject_id=kitchen.menu.burger.id)  # 1500 g of sauce
    stock_up(tenant_a, sauce, 200, 1)
    assert atlas.generate_prep_list(tenant_a.location, DAY) == 1
    task = PrepTask.objects.get(location=tenant_a.location, business_day=DAY)
    assert task.source == "atlas" and task.ingredient_id == sauce.id
    assert task.quantity == Decimal(2000)  # 1500 needed - 200 on hand = 1300 -> 2 batches
    assert "1500" in task.note and "200" in task.note and "2 ×" in task.note


def test_kds06_prep_list_is_idempotent_and_keeps_done_and_manual_tasks(tenant_a) -> None:
    kitchen = make_kitchen(tenant_a)
    sauce = with_prep(tenant_a, kitchen)
    forecast(tenant_a, "item", DAY, 50, subject_id=kitchen.menu.burger.id)
    atlas.generate_prep_list(tenant_a.location, DAY)
    atlas.generate_prep_list(tenant_a.location, DAY)
    assert PrepTask.objects.filter(location=tenant_a.location, ingredient=sauce).count() == 1
    manual = inv.add_prep_task(
        location=tenant_a.location, business_day=DAY, ingredient_id=kitchen.onion.id, quantity=5
    )
    task = PrepTask.objects.get(ingredient=sauce)
    inv.set_prep_task_done(task=task, done=True, actor=tenant_a.user("chef"))
    Forecast.objects.filter(subject="item").update(value=Decimal(200))  # forecast changes
    atlas.generate_prep_list(tenant_a.location, DAY)
    task.refresh_from_db()
    assert task.done_at is not None and task.quantity == Decimal(2000)
    assert PrepTask.objects.filter(pk=manual.pk).exists()


def test_kds06_prep_list_drops_open_task_when_stock_covers_the_forecast(tenant_a) -> None:
    kitchen = make_kitchen(tenant_a)
    sauce = with_prep(tenant_a, kitchen)
    forecast(tenant_a, "item", DAY, 10, subject_id=kitchen.menu.burger.id)
    atlas.generate_prep_list(tenant_a.location, DAY)
    assert PrepTask.objects.filter(ingredient=sauce).exists()
    stock_up(tenant_a, sauce, 1000, 1)
    assert atlas.generate_prep_list(tenant_a.location, DAY) == 0
    assert not PrepTask.objects.filter(ingredient=sauce).exists()


def test_inv08_suggests_one_po_per_supplier_with_explained_quantities(tenant_a) -> None:
    kitchen = make_kitchen(tenant_a)
    forecast(tenant_a, "item", DAY, 100, subject_id=kitchen.menu.burger.id)
    forecast(tenant_a, "item", date(2026, 10, 7), 100, subject_id=kitchen.menu.burger.id)
    inv.save_ingredient(
        organization=tenant_a.org,
        ingredient=kitchen.beef,
        data={"preferred_supplier_id": kitchen.supplier.id},
    )
    stock_up(tenant_a, kitchen.beef, 4000, 1)
    inv.set_stock_settings(
        ingredient=kitchen.beef, location=tenant_a.location, data={"par_level": 2000}
    )
    assert atlas.generate_purchase_suggestions(tenant_a.location, DAY) == 1
    rec = Recommendation.objects.get(kind="atlas.purchase_order")
    assert rec.domain == "atlas" and rec.view_permission == perms.INVENTORY_PURCHASE
    assert rec.dedupe_key == f"atlas:po:{kitchen.supplier.id}:{DAY.isoformat()}"
    # lead 2 days: 2 x 100 x (180 g / 0.9 yield) = 40000 + 2000 par - 4000 = 38000 -> 8 cases
    (line,) = rec.payload["lines"]
    assert line["quantity"] == "8" and "38000" in line["why"]
    assert "Fresh Foods" in rec.title and rec.explanation
    # same day again refreshes the open suggestion rather than adding another
    atlas.generate_purchase_suggestions(tenant_a.location, DAY)
    assert Recommendation.objects.filter(kind="atlas.purchase_order").count() == 1


def test_inv08_open_purchase_orders_count_as_on_order(tenant_a) -> None:
    kitchen = make_kitchen(tenant_a)
    inv.save_ingredient(
        organization=tenant_a.org,
        ingredient=kitchen.beef,
        data={"preferred_supplier_id": kitchen.supplier.id},
    )
    forecast(tenant_a, "item", DAY, 10, subject_id=kitchen.menu.burger.id)
    stock_up(tenant_a, kitchen.beef, 100, 1)
    assert atlas.generate_purchase_suggestions(tenant_a.location, DAY) == 1
    rec = Recommendation.objects.get(kind="atlas.purchase_order")
    services.approve(recommendation=rec, actor=tenant_a.user("gm"))
    assert PurchaseOrder.objects.filter(location=tenant_a.location, status="draft").count() == 1
    # a later day's run sees the draft PO as already on order and suggests nothing
    assert atlas.generate_purchase_suggestions(tenant_a.location, date(2026, 10, 7)) == 0


def test_inv08_nothing_to_order_when_stock_covers_use_and_par(tenant_a) -> None:
    kitchen = make_kitchen(tenant_a)
    inv.save_ingredient(
        organization=tenant_a.org,
        ingredient=kitchen.beef,
        data={"preferred_supplier_id": kitchen.supplier.id},
    )
    forecast(tenant_a, "item", DAY, 10, subject_id=kitchen.menu.burger.id)
    stock_up(tenant_a, kitchen.beef, 50000, 1)
    assert atlas.generate_purchase_suggestions(tenant_a.location, DAY) == 0
    assert not Recommendation.objects.filter(kind="atlas.purchase_order").exists()


def test_inv08_approving_needs_the_purchase_permission_and_makes_a_draft_po(tenant_a) -> None:
    kitchen = make_kitchen(tenant_a)
    inv.save_ingredient(
        organization=tenant_a.org,
        ingredient=kitchen.beef,
        data={"preferred_supplier_id": kitchen.supplier.id},
    )
    forecast(tenant_a, "item", DAY, 10, subject_id=kitchen.menu.burger.id)
    stock_up(tenant_a, kitchen.beef, 100, 1)
    atlas.generate_purchase_suggestions(tenant_a.location, DAY)
    rec = Recommendation.objects.get(kind="atlas.purchase_order")
    with pytest.raises(errors.PermissionDenied):
        services.approve(recommendation=rec, actor=tenant_a.user("server"))
    assert not PurchaseOrder.objects.exists()
    services.approve(recommendation=rec, actor=tenant_a.user("gm"))
    po = PurchaseOrder.objects.get()
    assert po.status == "draft" and po.supplier_id == kitchen.supplier.id
    assert inventory.open_order_quantities(tenant_a.location)
