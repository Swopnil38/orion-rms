import pytest

from apps.menu.tests.factories import make_menu, option

pytestmark = pytest.mark.django_db


def url(tenant, path: str) -> str:
    return f"/api/v1/locations/{tenant.location.id}/menu/{path}"


class TestCatalog:
    def test_catalog_shape_for_server(self, tenant_a, client_for) -> None:
        m = make_menu(tenant_a)
        r = client_for(tenant_a.user("server")).get(url(tenant_a, "catalog"))
        assert r.status_code == 200
        body = r.json()
        assert body["currency"] == "USD"
        burger = next(i for i in body["items"] if i["id"] == str(m.burger.id))
        assert burger["price"] == {"amount": 1650, "currency": "USD"}
        assert burger["modifier_group_ids"] == [str(m.temp.id), str(m.extras.id)]
        assert {g["name"] for g in body["modifier_groups"]} == {"Temperature", "Extras"}

    def test_catalog_query_budget(
        self, tenant_a, client_for, django_assert_max_num_queries
    ) -> None:
        make_menu(tenant_a)
        client = client_for(tenant_a.user("server"))
        with django_assert_max_num_queries(20):
            assert client.get(url(tenant_a, "catalog")).status_code == 200


class TestItems:
    def test_chef_creates_item_server_cannot(self, tenant_a, client_for) -> None:
        m = make_menu(tenant_a)
        payload = {
            "category_id": str(m.category.id),
            "name": "Salad",
            "price": 1100,
            "station": "cold",
        }
        r = client_for(tenant_a.user("server")).post(url(tenant_a, "items"), payload, format="json")
        assert r.status_code == 403
        r = client_for(tenant_a.user("chef")).post(url(tenant_a, "items"), payload, format="json")
        assert r.status_code == 201, r.content
        assert r.json()["effective_price"]["amount"] == 1100

    def test_float_price_rejected(self, tenant_a, client_for) -> None:
        m = make_menu(tenant_a)
        payload = {"category_id": str(m.category.id), "name": "Salad", "price": 11.5}
        r = client_for(tenant_a.user("chef")).post(url(tenant_a, "items"), payload, format="json")
        assert r.status_code == 400

    def test_location_price_override(self, tenant_a, client_for) -> None:
        m = make_menu(tenant_a)
        r = client_for(tenant_a.user("gm")).put(
            url(tenant_a, f"items/{m.burger.id}/price"), {"price_override": 1800}, format="json"
        )
        assert r.status_code == 200
        assert r.json()["effective_price"]["amount"] == 1800
        assert r.json()["price"]["amount"] == 1650

    def test_server_can_86_host_cannot(self, tenant_a, client_for) -> None:
        m = make_menu(tenant_a)
        path = url(tenant_a, f"items/{m.fries.id}/eighty-six")
        assert (
            client_for(tenant_a.user("host")).put(path, {"is_86d": True}, format="json").status_code
            == 403
        )
        r = client_for(tenant_a.user("server")).put(path, {"is_86d": True}, format="json")
        assert r.status_code == 200 and r.json()["is_86d"] is True
        listed = client_for(tenant_a.user("host")).get(url(tenant_a, "eighty-six")).json()
        assert [e["item_name"] for e in listed] == ["Fries"]

    def test_archive_hides_item(self, tenant_a, client_for) -> None:
        m = make_menu(tenant_a)
        client = client_for(tenant_a.user("chef"))
        assert client.delete(url(tenant_a, f"items/{m.soda.id}")).status_code == 204
        names = [i["name"] for i in client.get(url(tenant_a, "items")).json()]
        assert "Soda" not in names


class TestModifierGroups:
    def test_create_and_update_group(self, tenant_a, client_for) -> None:
        client = client_for(tenant_a.user("chef"))
        r = client.post(
            url(tenant_a, "modifier-groups"),
            {
                "name": "Size",
                "min_select": 1,
                "max_select": 1,
                "options": [{"name": "Small"}, {"name": "Large", "price_delta": 200}],
            },
            format="json",
        )
        assert r.status_code == 201, r.content
        group = r.json()
        large = next(o for o in group["options"] if o["name"] == "Large")
        assert large["price_delta"]["amount"] == 200
        r = client.put(
            url(tenant_a, f"modifier-groups/{group['id']}"),
            {
                "name": "Size",
                "min_select": 1,
                "max_select": 1,
                "options": [{"id": large["id"], "name": "Large"}],
            },
            format="json",
        )
        assert [o["name"] for o in r.json()["options"]] == ["Large"]


class TestCrossTenantObjects:
    """PLT-01: object IDs from another org are never reachable through your own location."""

    def test_other_org_object_ids_404(self, tenant_a, tenant_b, client_for) -> None:
        m = make_menu(tenant_a)
        client = client_for(tenant_b.user("owner"))
        for method, path, body in [
            ("get", f"items/{m.burger.id}", None),
            ("patch", f"items/{m.burger.id}", {"name": "x"}),
            ("put", f"items/{m.burger.id}/eighty-six", {"is_86d": True}),
            ("put", f"items/{m.burger.id}/price", {"price_override": 1}),
            ("delete", f"items/{m.burger.id}", None),
            ("patch", f"menus/{m.menu.id}", {"name": "x"}),
            ("put", f"modifier-groups/{m.temp.id}", {"name": "x", "options": []}),
            ("put", f"tax-categories/{m.tax.id}", {"name": "x", "rate_bp": 1}),
            ("patch", f"categories/{m.category.id}", {"name": "x"}),
        ]:
            r = getattr(client, method)(url(tenant_b, path), body, format="json")
            assert r.status_code == 404, (method, path, r.status_code)

    def test_cannot_attach_other_org_category_or_group(
        self, tenant_a, tenant_b, client_for
    ) -> None:
        m = make_menu(tenant_a)
        mb = make_menu(tenant_b)
        client = client_for(tenant_b.user("owner"))
        r = client.post(
            url(tenant_b, "items"),
            {"category_id": str(m.category.id), "name": "x", "price": 1},
            format="json",
        )
        assert r.status_code == 404
        r = client.patch(
            url(tenant_b, f"items/{mb.burger.id}"),
            {"modifier_group_ids": [str(m.temp.id)]},
            format="json",
        )
        assert r.status_code == 400
        assert option(m.temp, "Rare")  # untouched
