from decimal import Decimal

import pytest
from django.core import mail
from django.db import connection, transaction
from django.db.utils import ProgrammingError

from apps.audit.models import AuditEntry
from apps.core import errors
from apps.inventory import selectors, services
from apps.inventory.models import IngredientStock, MovementKind, POStatus, StockMovement
from apps.inventory.services import SaleLine
from apps.menu import selectors as menu_selectors
from apps.menu.tests.factories import option

from .factories import make_kitchen, stock_up

pytestmark = pytest.mark.django_db


def on_hand(tenant, ingredient) -> Decimal:
    return IngredientStock.objects.get(location=tenant.location, ingredient=ingredient).on_hand


class TestRecipes:
    def test_mnu04_plate_cost_from_weighted_average_cost(self, tenant_a) -> None:
        k = make_kitchen(tenant_a)
        stock_up(tenant_a, k.beef, 1000, 1)  # 1¢/g
        stock_up(tenant_a, k.beef, 1000, 2)  # now 1.5¢/g average
        stock_up(tenant_a, k.bun, 10, 50)
        stock_up(tenant_a, k.onion, 1000, 0)
        recipe = selectors.recipe_for_item(k.menu.burger)
        cost = selectors.plate_cost(tenant_a.location, recipe)
        # beef 180 g / 0.9 yield × 1.5¢ = 300¢; bun 50¢
        assert cost.total == 350
        assert {ln.ingredient_name: ln.cost for ln in cost.lines} == {
            "Ground beef": 300,
            "Brioche bun": 50,
            "Onion": 0,
        }

    def test_mnu04_sub_recipe_cost_and_cycle_rejected(self, tenant_a) -> None:
        k = make_kitchen(tenant_a)
        org = tenant_a.org
        sauce = services.save_ingredient(
            organization=org, data={"name": "Burger sauce", "base_unit": "ml", "is_prep": True}
        )
        base = services.save_ingredient(
            organization=org, data={"name": "Sauce base", "base_unit": "ml", "is_prep": True}
        )
        services.save_recipe(
            organization=org,
            prep_ingredient_id=base.id,
            yield_quantity=Decimal(1000),
            lines=[{"ingredient_id": k.onion.id, "quantity": Decimal(500)}],
        )
        services.save_recipe(
            organization=org,
            prep_ingredient_id=sauce.id,
            yield_quantity=Decimal(500),
            lines=[{"ingredient_id": base.id, "quantity": Decimal(500)}],
        )
        with pytest.raises(errors.ValidationError) as exc:
            services.save_recipe(
                organization=org,
                prep_ingredient_id=base.id,
                lines=[{"ingredient_id": sauce.id, "quantity": Decimal(1)}],
            )
        assert exc.value.code == "recipe_cycle"
        assert "Sauce base → Burger sauce → Sauce base" in exc.value.message
        with pytest.raises(errors.ValidationError):  # direct self-reference
            services.save_recipe(
                organization=org,
                prep_ingredient_id=base.id,
                lines=[{"ingredient_id": base.id, "quantity": Decimal(1)}],
            )
        # Cost of sauce flows through its sub-recipe: onion 2¢/g → base 1¢/ml → sauce 1¢/ml.
        stock_up(tenant_a, k.onion, 1000, 2)
        services.save_recipe(
            organization=org,
            item_id=k.menu.soda.id,
            lines=[{"ingredient_id": sauce.id, "quantity": Decimal(30)}],
        )
        assert (
            selectors.plate_cost(tenant_a.location, selectors.recipe_for_item(k.menu.soda)).total
            == 30
        )

    def test_invalid_yield_rejected(self, tenant_a) -> None:
        k = make_kitchen(tenant_a)
        with pytest.raises(errors.ValidationError):
            services.save_recipe(
                organization=tenant_a.org,
                item_id=k.menu.fries.id,
                lines=[
                    {"ingredient_id": k.potato.id, "quantity": 1, "yield_factor": Decimal("1.2")}
                ],
            )


class TestLedger:
    def test_inv02_on_hand_reconstructs_from_ledger(self, tenant_a) -> None:
        k = make_kitchen(tenant_a)
        stock_up(tenant_a, k.potato, 5000, 1)
        services.deplete_for_sale(
            location=tenant_a.location,
            lines=[
                SaleLine(source_id=k.menu.fries.id, item_id=k.menu.fries.id, quantity=Decimal(3))
            ],
        )
        services.log_waste(
            location=tenant_a.location,
            ingredient_id=k.potato.id,
            quantity=Decimal(100),
            reason="spoiled",
        )
        assert (
            on_hand(tenant_a, k.potato)
            == selectors.on_hand_from_ledger(tenant_a.location, k.potato)
            == Decimal(4150)
        )

    def test_inv02_ledger_is_append_only(self, tenant_a) -> None:
        k = make_kitchen(tenant_a)
        stock_up(tenant_a, k.potato, 10, 1)
        movement = StockMovement.objects.get(ingredient=k.potato)
        with pytest.raises(PermissionError):
            movement.save()
        with pytest.raises(PermissionError):
            movement.delete()
        with (
            pytest.raises(ProgrammingError, match="append-only"),
            transaction.atomic(),
            connection.cursor() as cursor,
        ):
            cursor.execute("UPDATE inventory_stockmovement SET quantity = 0")


class TestDepletion:
    def test_inv03_depletes_recipe_over_yield_with_modifiers(self, tenant_a) -> None:
        k = make_kitchen(tenant_a)
        for ing in (k.beef, k.bun, k.onion, k.bacon):
            stock_up(tenant_a, ing, 10_000, 1)
        line = SaleLine(
            source_id=k.menu.burger.id,
            item_id=k.menu.burger.id,
            quantity=Decimal(2),
            option_ids=[option(k.menu.extras, "Bacon").id, option(k.menu.extras, "No onions").id],
        )
        services.deplete_for_sale(location=tenant_a.location, lines=[line])
        assert on_hand(tenant_a, k.beef) == Decimal(10_000) - Decimal(400)  # 180/0.9 × 2
        assert on_hand(tenant_a, k.bun) == Decimal(9_998)
        assert on_hand(tenant_a, k.bacon) == Decimal(9_940)
        assert on_hand(tenant_a, k.onion) == Decimal(10_000)  # 20 used, 20 removed

    def test_inv03_replayed_depletion_counts_once_and_reversal_restores(self, tenant_a) -> None:
        k = make_kitchen(tenant_a)
        stock_up(tenant_a, k.potato, 1000, 1)
        line = SaleLine(source_id=k.menu.fries.id, item_id=k.menu.fries.id, quantity=Decimal(1))
        assert services.deplete_for_sale(location=tenant_a.location, lines=[line]) == 1
        assert services.deplete_for_sale(location=tenant_a.location, lines=[line]) == 0
        assert on_hand(tenant_a, k.potato) == Decimal(750)
        services.reverse_sale(location=tenant_a.location, source_id=line.source_id)
        services.reverse_sale(location=tenant_a.location, source_id=line.source_id)
        assert on_hand(tenant_a, k.potato) == Decimal(1000)

    def test_mnu05_auto_86_when_ingredient_runs_out_and_back_on_restock(self, tenant_a) -> None:
        k = make_kitchen(tenant_a)
        stock_up(tenant_a, k.potato, 250, 1)
        services.deplete_for_sale(
            location=tenant_a.location,
            lines=[
                SaleLine(source_id=k.menu.fries.id, item_id=k.menu.fries.id, quantity=Decimal(1))
            ],
        )
        settings = menu_selectors.item_settings_for_location(tenant_a.location)[k.menu.fries.id]
        assert settings.is_86d and settings.eighty_six_reason == "out_of_stock"
        stock_up(tenant_a, k.potato, 1000, 1)
        settings.refresh_from_db()
        assert not settings.is_86d

    def test_manual_86_survives_restock(self, tenant_a) -> None:
        from apps.menu import services as menu_services

        k = make_kitchen(tenant_a)
        menu_services.set_86(item=k.menu.fries, location=tenant_a.location, is_86d=True)
        stock_up(tenant_a, k.potato, 100, 1)
        assert menu_selectors.item_settings_for_location(tenant_a.location)[k.menu.fries.id].is_86d

    def test_low_stock_notifies_purchasers(self, tenant_a) -> None:
        from apps.notifications.models import Notification

        k = make_kitchen(tenant_a)
        stock_up(tenant_a, k.potato, 1000, 1)
        services.set_stock_settings(
            ingredient=k.potato, location=tenant_a.location, data={"reorder_point": Decimal(800)}
        )
        services.log_waste(
            location=tenant_a.location,
            ingredient_id=k.potato.id,
            quantity=Decimal(300),
            reason="spoiled",
        )
        notified = set(
            Notification.objects.filter(kind="inventory.low_stock").values_list(
                "user_id", flat=True
            )
        )
        assert tenant_a.user("chef").pk in notified and tenant_a.user("server").pk not in notified


class TestPurchasing:
    def test_inv04_po_email_partial_receipt_and_weighted_cost(
        self, tenant_a, django_capture_on_commit_callbacks
    ) -> None:
        k = make_kitchen(tenant_a)
        case = k.beef.purchase_units.get()
        stock_up(tenant_a, k.beef, 5000, 1)  # 5 kg at 1¢/g
        po = services.create_purchase_order(
            location=tenant_a.location,
            supplier_id=k.supplier.id,
            lines=[
                {
                    "ingredient_id": k.beef.id,
                    "purchase_unit_id": case.id,
                    "quantity": Decimal(2),
                    "unit_price": 10000,
                }
            ],
        )
        assert po.number == 1
        with django_capture_on_commit_callbacks(execute=True):
            services.send_purchase_order(order=po)
        assert mail.outbox[-1].attachments[0][0] == "PO-1.pdf"
        assert mail.outbox[-1].attachments[0][1][:4] == b"%PDF"
        line = po.lines.get()
        # Receive 1 of 2 cases at a new price ($150/case = 3¢/g).
        services.receive(
            location=tenant_a.location,
            order_id=po.id,
            lines=[
                {
                    "order_line_id": line.id,
                    "ingredient_id": k.beef.id,
                    "purchase_unit_id": case.id,
                    "quantity": Decimal(1),
                    "unit_price": 15000,
                }
            ],
        )
        po.refresh_from_db()
        assert po.status == POStatus.PARTIAL
        stock = IngredientStock.objects.get(location=tenant_a.location, ingredient=k.beef)
        assert stock.on_hand == Decimal(10_000)
        assert stock.avg_unit_cost == Decimal(2)  # (5000×1 + 5000×3) / 10000
        services.receive(
            location=tenant_a.location,
            order_id=po.id,
            lines=[
                {
                    "order_line_id": line.id,
                    "ingredient_id": k.beef.id,
                    "purchase_unit_id": case.id,
                    "quantity": Decimal(1),
                    "unit_price": 15000,
                }
            ],
        )
        po.refresh_from_db()
        assert po.status == POStatus.RECEIVED
        with pytest.raises(errors.InvalidTransition):
            services.receive(
                location=tenant_a.location,
                order_id=po.id,
                lines=[{"ingredient_id": k.beef.id, "quantity": Decimal(1), "unit_price": 1}],
            )

    def test_po_numbers_are_per_location_and_sequential(self, tenant_a) -> None:
        k = make_kitchen(tenant_a)
        lines = [{"ingredient_id": k.bun.id, "quantity": Decimal(10), "unit_price": 50}]
        a = services.create_purchase_order(
            location=tenant_a.location, supplier_id=k.supplier.id, lines=lines
        )
        b = services.create_purchase_order(
            location=tenant_a.location, supplier_id=k.supplier.id, lines=lines
        )
        assert (a.number, b.number) == (1, 2)

    def test_sent_po_cannot_be_edited(self, tenant_a) -> None:
        k = make_kitchen(tenant_a)
        po = services.create_purchase_order(
            location=tenant_a.location,
            supplier_id=k.supplier.id,
            lines=[{"ingredient_id": k.bun.id, "quantity": Decimal(1), "unit_price": 1}],
        )
        services.send_purchase_order(order=po)
        with pytest.raises(errors.InvalidTransition):
            services.update_purchase_order(order=po, data={"notes": "x"})


class TestCounts:
    def test_inv05_variance_and_approval_posts_adjustments(self, tenant_a) -> None:
        k = make_kitchen(tenant_a)
        stock_up(tenant_a, k.potato, 1000, 2)
        count = services.start_count(location=tenant_a.location)
        services.record_counts(
            count=count, lines=[{"ingredient_id": k.potato.id, "counted_quantity": Decimal(900)}]
        )
        # A sale during the count does not distort the variance.
        services.deplete_for_sale(
            location=tenant_a.location,
            lines=[
                SaleLine(source_id=k.menu.fries.id, item_id=k.menu.fries.id, quantity=Decimal(1))
            ],
        )
        with pytest.raises(errors.InvalidTransition):
            services.approve_count(count=count, actor=tenant_a.user("gm"))
        services.submit_count(count=count)
        [variance] = selectors.count_variance(count)
        assert variance.variance == Decimal(-100) and variance.variance_value == -200
        services.approve_count(count=count, actor=tenant_a.user("gm"))
        assert on_hand(tenant_a, k.potato) == Decimal(650)  # 1000 − 250 sold − 100 variance
        assert AuditEntry.objects.filter(
            action="inventory.count_approved", object_id=str(count.id)
        ).exists()
        with pytest.raises(errors.InvalidTransition):
            services.approve_count(count=count, actor=tenant_a.user("gm"))


class TestPrepAndWaste:
    def test_inv06_prep_batch_consumes_ingredients_and_adds_stock(self, tenant_a) -> None:
        from datetime import date

        k = make_kitchen(tenant_a)
        org = tenant_a.org
        soup = services.save_ingredient(
            organization=org,
            data={"name": "Soup base", "base_unit": "ml", "is_prep": True, "shelf_life_days": 3},
        )
        services.save_recipe(
            organization=org,
            prep_ingredient_id=soup.id,
            yield_quantity=Decimal(4000),
            lines=[
                {
                    "ingredient_id": k.onion.id,
                    "quantity": Decimal(1000),
                    "yield_factor": Decimal("0.8"),
                }
            ],
        )
        stock_up(tenant_a, k.onion, 5000, 1)
        task = services.add_prep_task(
            location=tenant_a.location,
            business_day=date(2026, 10, 4),
            ingredient_id=soup.id,
            quantity=Decimal(8000),
        )
        batch = services.produce_batch(
            location=tenant_a.location,
            ingredient_id=soup.id,
            quantity=Decimal(8000),
            task_id=task.id,
        )
        assert on_hand(tenant_a, k.onion) == Decimal(2500)  # 2 batches × 1000 / 0.8
        assert on_hand(tenant_a, soup) == Decimal(8000)
        assert batch.unit_cost == Decimal("0.3125")  # 2500¢ / 8000 ml
        assert batch.expires_at is not None
        task.refresh_from_db()
        assert task.done_at is not None

    def test_kds06_waste_of_menu_item_depletes_recipe(self, tenant_a) -> None:
        k = make_kitchen(tenant_a)
        stock_up(tenant_a, k.potato, 1000, 2)
        entry = services.log_waste(
            location=tenant_a.location,
            item_id=k.menu.fries.id,
            quantity=Decimal(2),
            reason="dropped",
        )
        assert on_hand(tenant_a, k.potato) == Decimal(500)
        assert entry.cost == 1000
        assert StockMovement.objects.filter(kind=MovementKind.WASTE, reason="dropped").count() == 1
