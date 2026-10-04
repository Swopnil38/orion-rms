from datetime import datetime, time
from zoneinfo import ZoneInfo

import pytest

from apps.audit.models import AuditEntry
from apps.core import errors
from apps.menu import selectors, services
from apps.menu.models import MenuAvailability

from .factories import make_menu, option

pytestmark = pytest.mark.django_db


class TestModifiers:
    def test_mnu03_required_group_unsatisfied_is_rejected(self, tenant_a) -> None:
        m = make_menu(tenant_a)
        with pytest.raises(errors.ValidationError) as exc:
            selectors.resolve_modifiers(m.burger, [])
        assert exc.value.code == "modifiers_invalid"
        assert "Temperature" in exc.value.message

    def test_mnu03_max_select_enforced(self, tenant_a) -> None:
        m = make_menu(tenant_a)
        picks = [
            {"option_id": option(m.temp, "Rare").id},
            {"option_id": option(m.temp, "Well done").id},
        ]
        with pytest.raises(errors.ValidationError):
            selectors.resolve_modifiers(m.burger, picks)

    def test_mnu03_valid_selection_returns_price_deltas(self, tenant_a) -> None:
        m = make_menu(tenant_a)
        chosen = selectors.resolve_modifiers(
            m.burger,
            [{"option_id": option(m.temp, "Rare").id}, {"option_id": option(m.extras, "Bacon").id}],
        )
        assert sorted(c.price_delta for c in chosen) == [0, 250]

    def test_mnu03_option_from_unlinked_group_rejected(self, tenant_a) -> None:
        m = make_menu(tenant_a)
        with pytest.raises(errors.ValidationError):
            selectors.resolve_modifiers(m.fries, [{"option_id": option(m.temp, "Rare").id}])

    def test_mnu03_nested_group_one_level(self, tenant_a) -> None:
        m = make_menu(tenant_a)
        org = tenant_a.org
        sauce = services.save_modifier_group(
            organization=org,
            data={
                "name": "Sauce",
                "min_select": 1,
                "max_select": 1,
                "options": [{"name": "Aioli"}, {"name": "Ketchup"}],
            },
        )
        side = services.save_modifier_group(
            organization=org,
            data={
                "name": "Side",
                "min_select": 1,
                "max_select": 1,
                "options": [{"name": "Fries", "child_group_ids": [sauce.id]}, {"name": "Salad"}],
            },
        )
        services.update_item(item=m.fries, data={"modifier_group_ids": [side.id]})
        fries_opt = option(side, "Fries")
        with pytest.raises(errors.ValidationError):  # child group required but not chosen
            selectors.resolve_modifiers(m.fries, [{"option_id": fries_opt.id}])
        chosen = selectors.resolve_modifiers(
            m.fries,
            [{"option_id": fries_opt.id, "children": [{"option_id": option(sauce, "Aioli").id}]}],
        )
        assert [c.name for c in chosen] == ["Fries", "Aioli"]
        assert chosen[1].parent_option_id == fries_opt.id
        # A group whose options open groups cannot itself be a child (one level only).
        with pytest.raises(errors.ValidationError):
            services.save_modifier_group(
                organization=org,
                data={"name": "Combo", "options": [{"name": "Meal", "child_group_ids": [side.id]}]},
            )

    def test_min_greater_than_max_rejected(self, tenant_a) -> None:
        with pytest.raises(errors.ValidationError):
            services.save_modifier_group(
                organization=tenant_a.org,
                data={"name": "X", "min_select": 3, "max_select": 2, "options": []},
            )

    def test_removed_options_are_deactivated_not_deleted(self, tenant_a) -> None:
        m = make_menu(tenant_a)
        keep = option(m.temp, "Rare")
        services.save_modifier_group(
            organization=tenant_a.org,
            group=m.temp,
            data={"name": "Temperature", "options": [{"id": keep.id, "name": "Rare"}]},
        )
        assert m.temp.options.filter(is_active=True).count() == 1
        assert m.temp.options.count() == 3


class TestPricesAndTaxes:
    def test_location_price_override_wins_and_is_audited(self, tenant_a) -> None:
        m = make_menu(tenant_a)
        services.set_location_price(item=m.burger, location=tenant_a.location, price=1800)
        catalog = selectors.catalog_for_location(
            tenant_a.location, at=datetime.now(tz=ZoneInfo("UTC"))
        )
        burger = next(i for i in catalog.items if i.id == m.burger.id)
        assert burger.price == 1800
        assert burger.tax_rate_bp == 875
        entry = AuditEntry.objects.get(action="menu.price_changed", object_id=str(m.burger.id))
        assert entry.before == {"price_override": None} and entry.after == {"price_override": 1800}

    def test_base_price_change_is_audited(self, tenant_a) -> None:
        m = make_menu(tenant_a)
        services.update_item(item=m.fries, data={"price": 650})
        assert AuditEntry.objects.filter(action="menu.price_changed", after={"price": 650}).exists()

    @pytest.mark.parametrize("bad", [-1, 1.5, "12"])
    def test_price_must_be_non_negative_integer_cents(self, tenant_a, bad) -> None:
        m = make_menu(tenant_a)
        with pytest.raises(errors.ValidationError):
            services.update_item(item=m.fries, data={"price": bad})

    def test_tax_rate_bounds(self, tenant_a) -> None:
        with pytest.raises(errors.ValidationError):
            services.save_tax_category(
                organization=tenant_a.org, location=tenant_a.location, name="X", rate_bp=10_001
            )


class TestEightySix:
    def test_mnu05_86_reflected_in_catalog_and_list(
        self, tenant_a, django_capture_on_commit_callbacks
    ) -> None:
        m = make_menu(tenant_a)
        with django_capture_on_commit_callbacks(execute=True):
            services.set_86(item=m.fries, location=tenant_a.location, is_86d=True)
        catalog = selectors.catalog_for_location(
            tenant_a.location, at=datetime.now(tz=ZoneInfo("UTC"))
        )
        assert next(i for i in catalog.items if i.id == m.fries.id).is_86d
        assert [e.item_id for e in selectors.eighty_six_list(tenant_a.location)] == [m.fries.id]
        services.set_86(item=m.fries, location=tenant_a.location, is_86d=False)
        assert not selectors.eighty_six_list(tenant_a.location).exists()

    def test_mnu05_86_publishes_event(self, tenant_a, django_capture_on_commit_callbacks) -> None:
        from apps.core import events
        from apps.menu.events import ItemAvailabilityChanged

        m = make_menu(tenant_a)
        seen: list[ItemAvailabilityChanged] = []
        events.subscribe(ItemAvailabilityChanged)(seen.append)
        try:
            with django_capture_on_commit_callbacks(execute=True):
                services.set_86(
                    item=m.fries, location=tenant_a.location, is_86d=True, reason="out_of_stock"
                )
        finally:
            events.unsubscribe(ItemAvailabilityChanged, seen.append)
        assert seen and seen[0].item_id == m.fries.id and seen[0].reason == "out_of_stock"

    def test_mnu05_86_broadcasts_to_pos(
        self, tenant_a, django_capture_on_commit_callbacks, monkeypatch
    ) -> None:
        from apps.core import realtime

        m = make_menu(tenant_a)
        sent: list[tuple[str, str, str, dict[str, object]]] = []
        monkeypatch.setattr(
            realtime,
            "broadcast",
            lambda loc, topic, event, data=None: sent.append((str(loc), topic, event, data or {})),
        )
        with django_capture_on_commit_callbacks(execute=True):
            services.set_86(item=m.fries, location=tenant_a.location, is_86d=True)
            services.set_86(item=m.fries, location=tenant_a.location, is_86d=True)  # no change
        assert sent == [
            (
                str(tenant_a.location.id),
                "pos",
                "menu.86_changed",
                {"item_id": str(m.fries.id), "is_86d": True},
            )
        ]

    def test_86_is_per_location(self, tenant_a) -> None:
        from apps.tenancy import services as tenancy

        m = make_menu(tenant_a)
        other = tenancy.create_location(brand=tenant_a.location.brand, name="Second")
        services.set_86(item=m.fries, location=tenant_a.location, is_86d=True)
        assert not selectors.eighty_six_list(other).exists()


class TestAvailability:
    def test_mnu01_windows(self, tenant_a) -> None:
        m = make_menu(tenant_a)
        services.set_menu_availability(
            menu=m.menu,
            location=tenant_a.location,
            offered=True,
            windows=[services.window(4, "17:00", "02:00")],  # Friday 5pm to Saturday 2am
        )
        w = list(MenuAvailability.objects.filter(menu=m.menu))
        tz = ZoneInfo("UTC")
        assert selectors.menu_is_available(w, datetime(2026, 10, 2, 18, 0, tzinfo=tz))  # Friday
        assert selectors.menu_is_available(w, datetime(2026, 10, 3, 1, 30, tzinfo=tz))  # Sat 01:30
        assert not selectors.menu_is_available(w, datetime(2026, 10, 3, 2, 0, tzinfo=tz))
        assert not selectors.menu_is_available(w, datetime(2026, 10, 2, 16, 59, tzinfo=tz))
        assert w[0].start_time == time(17, 0)

    def test_menu_not_offered_is_excluded_from_catalog(self, tenant_a) -> None:
        m = make_menu(tenant_a)
        services.set_menu_availability(
            menu=m.menu, location=tenant_a.location, offered=False, windows=[]
        )
        catalog = selectors.catalog_for_location(
            tenant_a.location, at=datetime.now(tz=ZoneInfo("UTC"))
        )
        assert catalog.items == [] and catalog.menus == []
