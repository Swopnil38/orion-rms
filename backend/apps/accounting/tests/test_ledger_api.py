"""FIN-06 in-house ledger API: permissions, tenant and location isolation, shapes, CSV."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

import pytest
from freezegun import freeze_time

from apps.accounting import ledger_selectors as sel
from apps.accounting import ledger_services as ledger
from apps.accounts import services as accounts_services
from apps.accounts.models import User
from apps.tenancy import services as tenancy

from .factories import DAY, LATER, NOW, chart, manual, sell_day

pytestmark = pytest.mark.django_db
D = date.fromisoformat(DAY)


def base(tenant: Any) -> str:
    return f"/api/v1/locations/{tenant.location.id}/accounting/ledger"


def idem() -> dict[str, str]:
    return {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}


def body(tenant: Any, amount: int = 1_000, **extra: Any) -> dict[str, Any]:
    accounts = chart(tenant)
    return {
        "entry_date": DAY,
        "memo": "Petty cash",
        "lines": [
            {"account_id": str(accounts["6900"].id), "debit": amount},
            {"account_id": str(accounts["1000"].id), "credit": amount},
        ],
        **extra,
    }


# --- Permissions ---------------------------------------------------------------------------------

READ = "view"
POST = "post"
MANAGE = "manage"


@freeze_time(LATER)
@pytest.mark.parametrize(
    ("role", "need", "allowed"),
    [
        ("owner", READ, True),
        ("gm", READ, True),
        ("shift_manager", READ, False),
        ("server", READ, False),
        ("owner", POST, True),
        ("gm", POST, True),
        ("shift_manager", POST, False),
        ("server", POST, False),
        ("owner", MANAGE, True),
        ("gm", MANAGE, False),
        ("shift_manager", MANAGE, False),
    ],
)
def test_fin06_ledger_permissions_by_role(tenant_a, client_for, role, need, allowed) -> None:
    c = client_for(tenant_a.user(role))
    acct = chart(tenant_a)["6900"]
    entry = manual(tenant_a, "6900", "1000", 100)
    calls = {
        READ: [
            ("get", "/accounts", None),
            ("get", f"/entries/{entry.id}", None),
            ("get", "/entries", None),
            ("get", "/periods", None),
            ("get", "/reports/trial-balance", None),
            ("get", "/reports/profit-loss", None),
            ("get", "/reports/balance-sheet", None),
            ("get", f"/reports/general-ledger?account={acct.id}", None),
        ],
        POST: [
            ("post", "/entries", body(tenant_a, reference=f"r-{role}")),
            ("post", f"/entries/{entry.id}/reverse", {"memo": "Oops"}),
            ("post", "/post-day", {"business_day": DAY}),
        ],
        MANAGE: [
            ("post", "/accounts", {"code": "7100", "name": "X", "type": "expense"}),
            ("patch", f"/accounts/{acct.id}", {"name": "Renamed"}),
            ("post", "/periods/lock", {"through": "2026-10-01"}),
            ("post", "/periods/unlock", {}),
        ],
    }[need]
    for method, path, payload in calls:
        r = getattr(c, method)(base(tenant_a) + path, payload, format="json", **idem())
        if allowed:
            assert r.status_code not in (401, 403, 404), (path, r.status_code, r.content)
        else:
            assert r.status_code == 403, (path, r.status_code)
            assert r.json()["error"]["code"] == "permission_denied"


def test_fin06_ledger_permission_grants() -> None:
    from apps.accounts.permissions import PERMISSION_ROLES, Role

    assert PERMISSION_ROLES["accounting.post"] == frozenset({Role.OWNER, Role.GM})
    assert PERMISSION_ROLES["accounting.manage"] == frozenset({Role.OWNER})
    assert PERMISSION_ROLES["accounting.view"] == frozenset({Role.OWNER, Role.GM})


# --- Tenant and location isolation ---------------------------------------------------------------


@freeze_time(LATER)
def test_fin06_other_organization_gets_404_on_every_ledger_endpoint(
    tenant_a, tenant_b, client_for
) -> None:
    entry = manual(tenant_a, "6900", "1000", 100)
    acct = chart(tenant_a)["6900"]
    c = client_for(tenant_b.user("owner"))  # holds every permission in org B
    paths = [
        ("get", "/accounts", None),
        ("post", "/accounts", {"code": "7100", "name": "X", "type": "expense"}),
        ("patch", f"/accounts/{acct.id}", {"name": "Hijack"}),
        ("get", "/entries", None),
        ("post", "/entries", body(tenant_a)),
        ("get", f"/entries/{entry.id}", None),
        ("post", f"/entries/{entry.id}/reverse", {"memo": "x"}),
        ("post", "/post-day", {"business_day": DAY}),
        ("get", "/periods", None),
        ("post", "/periods/lock", {"through": "2026-10-01"}),
        ("post", "/periods/unlock", {}),
        ("get", "/reports/trial-balance", None),
        ("get", "/reports/profit-loss", None),
        ("get", "/reports/balance-sheet", None),
        ("get", f"/reports/general-ledger?account={acct.id}", None),
    ]
    for method, path, payload in paths:
        r = getattr(c, method)(base(tenant_a) + path, payload, format="json", **idem())
        assert r.status_code == 404, (path, r.status_code)
    assert sel.get_account(tenant_a.org, acct.id).name == acct.name  # untouched
    assert not sel.entries(tenant_a.location, source="reversal").exists()


@freeze_time(LATER)
def test_fin06_org_b_cannot_use_org_a_accounts_or_entries_at_its_own_location(
    tenant_a, tenant_b, client_for
) -> None:
    entry_a = manual(tenant_a, "6900", "1000", 100)
    foreign = chart(tenant_a)["6900"]
    mine = chart(tenant_b)
    c = client_for(tenant_b.user("owner"))
    r = c.post(
        base(tenant_b) + "/entries",
        {
            **body(tenant_b),
            "lines": [
                {"account_id": str(foreign.id), "debit": 5},
                {"account_id": str(mine["1000"].id), "credit": 5},
            ],
        },
        format="json",
        **idem(),
    )
    assert r.status_code == 400
    assert c.get(base(tenant_b) + f"/entries/{entry_a.id}").status_code == 404
    assert (
        c.post(
            base(tenant_b) + f"/entries/{entry_a.id}/reverse",
            {"memo": "x"},
            format="json",
            **idem(),
        ).status_code
        == 404
    )
    assert (
        c.patch(
            base(tenant_b) + f"/accounts/{foreign.id}", {"name": "x"}, format="json", **idem()
        ).status_code
        == 404
    )
    assert (
        c.get(base(tenant_b) + f"/reports/general-ledger?account={foreign.id}").status_code == 404
    )
    listed = c.get(base(tenant_b) + "/entries").json()
    assert listed["count"] == 0


@freeze_time(LATER)
def test_fin06_other_location_of_the_same_org_is_denied_and_invisible(tenant_a, client_for) -> None:
    other = tenancy.create_location(brand=tenant_a.location.brand, name="Second", slug="second")
    gm_there = accounts_services.create_user(
        email="gm2@alpha.test", full_name="GM Two", password="correct-horse-battery-staple"
    )
    accounts_services.grant_role(
        user=gm_there, organization=tenant_a.org, role="gm", location=other
    )
    entry_main = manual(tenant_a, "6900", "1000", 100)
    entry_other = manual(tenant_a, "6900", "1000", 300, location=other, reference="other")
    c = client_for(gm_there)
    # No access to the first location at all.
    assert c.get(base(tenant_a) + "/entries").status_code == 404
    assert c.get(base(tenant_a) + "/reports/trial-balance").status_code == 404
    assert (
        c.post(base(tenant_a) + "/entries", body(tenant_a), format="json", **idem()).status_code
        == 404
    )
    # At its own location it sees only its own entries.
    url = f"/api/v1/locations/{other.id}/accounting/ledger"
    listed = c.get(url + "/entries").json()
    assert [e["id"] for e in listed["results"]] == [str(entry_other.id)]
    assert c.get(url + f"/entries/{entry_main.id}").status_code == 404
    assert (
        c.post(
            url + f"/entries/{entry_main.id}/reverse", {"memo": "x"}, format="json", **idem()
        ).status_code
        == 404
    )
    tb = c.get(url + "/reports/trial-balance").json()
    assert tb["total_debit"] == 300
    assert User.objects.filter(pk=gm_there.pk).exists()


def test_fin06_unauthenticated_calls_are_rejected(tenant_a, api) -> None:
    assert api.get(base(tenant_a) + "/entries").status_code == 401
    assert api.post(base(tenant_a) + "/post-day", {}, format="json", **idem()).status_code == 401


# --- Accounts ------------------------------------------------------------------------------------


def test_fin06_accounts_api_seeds_creates_renames_and_deactivates(tenant_a, client_for) -> None:
    c = client_for(tenant_a.user("owner"))
    rows = c.get(base(tenant_a) + "/accounts").json()
    assert {r["code"] for r in rows} >= {"1000", "2100", "4000", "5000", "6100"}
    assert set(rows[0]) == {"id", "code", "name", "type", "system_key", "is_active"}
    made = c.post(
        base(tenant_a) + "/accounts",
        {"code": "6150", "name": "Insurance", "type": "expense"},
        format="json",
        **idem(),
    )
    assert made.status_code == 201 and made.json()["is_active"] is True
    dup = c.post(
        base(tenant_a) + "/accounts",
        {"code": "6150", "name": "Again", "type": "expense"},
        format="json",
        **idem(),
    )
    assert dup.status_code == 400 and "code" in dup.json()["error"]["fields"]
    url = base(tenant_a) + f"/accounts/{made.json()['id']}"
    assert c.patch(url, {"name": "Biz insurance"}, format="json", **idem()).json()["name"] == (
        "Biz insurance"
    )
    off = c.patch(url, {"is_active": False}, format="json", **idem())
    assert off.json()["is_active"] is False
    active_only = c.get(base(tenant_a) + "/accounts?include_inactive=false").json()
    assert "6150" not in {r["code"] for r in active_only}
    cash = next(r for r in rows if r["code"] == "1000")
    refused = c.patch(
        base(tenant_a) + f"/accounts/{cash['id']}", {"is_active": False}, format="json", **idem()
    )
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "account_in_use"


# --- Entries -------------------------------------------------------------------------------------


@freeze_time(LATER)
def test_fin06_manual_entry_round_trip_and_reversal(tenant_a, client_for) -> None:
    c = client_for(tenant_a.user("gm"))
    made = c.post(base(tenant_a) + "/entries", body(tenant_a, 1_250), format="json", **idem())
    assert made.status_code == 201
    entry = made.json()
    assert set(entry) >= {
        "id",
        "entry_date",
        "source",
        "reference",
        "memo",
        "total",
        "currency",
        "line_count",
        "reverses_id",
        "is_reversed",
        "created_at",
        "created_by_id",
        "reversed_by_id",
        "lines",
    }
    assert entry["total"] == 1_250 and entry["source"] == "manual" and entry["line_count"] == 2
    assert entry["currency"] == tenant_a.location.currency and entry["is_reversed"] is False
    assert {ln["account_code"] for ln in entry["lines"]} == {"6900", "1000"}
    detail = c.get(base(tenant_a) + f"/entries/{entry['id']}").json()
    assert detail["lines"] == entry["lines"]

    rev = c.post(
        base(tenant_a) + f"/entries/{entry['id']}/reverse",
        {"memo": "Wrong"},
        format="json",
        **idem(),
    )
    assert rev.status_code == 201 and rev.json()["reverses_id"] == entry["id"]
    after = c.get(base(tenant_a) + f"/entries/{entry['id']}").json()
    assert after["is_reversed"] is True and after["reversed_by_id"] == rev.json()["id"]
    listing = c.get(base(tenant_a) + "/entries").json()
    assert listing["count"] == 2 and {e["source"] for e in listing["results"]} == {
        "manual",
        "reversal",
    }
    only = c.get(base(tenant_a) + "/entries?source=reversal").json()
    assert only["count"] == 1
    assert c.get(base(tenant_a) + "/entries?source=bogus").status_code == 400
    window = c.get(base(tenant_a) + "/entries?start=2026-10-06").json()
    assert window["count"] == 0


@freeze_time(LATER)
def test_fin06_entry_api_rejects_bad_input(tenant_a, client_for) -> None:
    c = client_for(tenant_a.user("owner"))
    unbalanced = body(tenant_a)
    unbalanced["lines"][1]["credit"] = 999
    bad = c.post(base(tenant_a) + "/entries", unbalanced, format="json", **idem())
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "unbalanced_entry"
    neg = body(tenant_a)
    neg["lines"][0]["debit"] = -5
    assert c.post(base(tenant_a) + "/entries", neg, format="json", **idem()).status_code == 400
    one = body(tenant_a)
    one["lines"] = one["lines"][:1]
    assert c.post(base(tenant_a) + "/entries", one, format="json", **idem()).status_code == 400
    future = body(tenant_a, entry_date="2026-12-01")
    assert c.post(base(tenant_a) + "/entries", future, format="json", **idem()).status_code == 400
    assert not sel.entries(tenant_a.location).exists()


@freeze_time(LATER)
def test_fin06_entry_post_replays_with_the_same_reference_and_idempotency_key(
    tenant_a, client_for
) -> None:
    c = client_for(tenant_a.user("owner"))
    payload = body(tenant_a, reference="ui-1")
    key = idem()
    a = c.post(base(tenant_a) + "/entries", payload, format="json", **key)
    b = c.post(base(tenant_a) + "/entries", payload, format="json", **key)  # same request key
    other = c.post(base(tenant_a) + "/entries", payload, format="json", **idem())  # new key
    assert a.json()["id"] == b.json()["id"] == other.json()["id"]
    assert sel.entries(tenant_a.location).count() == 1


@freeze_time(LATER)
def test_fin06_locked_period_is_a_422_with_a_clear_code(tenant_a, client_for) -> None:
    owner = client_for(tenant_a.user("owner"))
    lock = owner.post(base(tenant_a) + "/periods/lock", {"through": DAY}, format="json", **idem())
    assert lock.status_code == 200 and lock.json() == {"locked_through": DAY}
    assert owner.get(base(tenant_a) + "/periods").json() == {"locked_through": DAY}
    r = owner.post(base(tenant_a) + "/entries", body(tenant_a), format="json", **idem())
    assert r.status_code == 422 and r.json()["error"]["code"] == "period_locked"
    open_up = owner.post(base(tenant_a) + "/periods/unlock", {}, format="json", **idem())
    assert open_up.json() == {"locked_through": None}
    ok = owner.post(base(tenant_a) + "/entries", body(tenant_a), format="json", **idem())
    assert ok.status_code == 201
    too_soon = owner.post(
        base(tenant_a) + "/periods/lock", {"through": "2026-10-06"}, format="json", **idem()
    )
    assert too_soon.status_code == 400


def test_fin06_post_day_endpoint_posts_once(tenant_a, menu, client_for) -> None:
    with freeze_time(NOW):
        sell_day(tenant_a, menu)
    c = client_for(tenant_a.user("gm"))
    with freeze_time(LATER):
        first = c.post(base(tenant_a) + "/post-day", {"business_day": DAY}, format="json", **idem())
        again = c.post(base(tenant_a) + "/post-day", {"business_day": DAY}, format="json", **idem())
        today = c.post(
            base(tenant_a) + "/post-day", {"business_day": "2026-10-06"}, format="json", **idem()
        )
    assert first.status_code == 200 and first.json()["posted"] is True
    assert first.json()["entry"]["source"] == "daily_sales"
    assert first.json()["entry"]["id"] == again.json()["entry"]["id"]
    assert today.status_code == 400  # the day is not over
    assert sel.entries(tenant_a.location, source="daily_sales").count() == 1


def test_fin06_post_day_with_no_sales_says_so(tenant_a, client_for) -> None:
    with freeze_time(LATER):
        r = client_for(tenant_a.user("owner")).post(
            base(tenant_a) + "/post-day", {"business_day": DAY}, format="json", **idem()
        )
    assert r.status_code == 200 and r.json() == {
        "business_day": DAY,
        "posted": False,
        "entry": None,
    }


# --- Reports -------------------------------------------------------------------------------------


@pytest.fixture
def booked(tenant_a, menu):  # type: ignore[no-untyped-def]
    with freeze_time(NOW):
        sell_day(tenant_a, menu)
    with freeze_time(LATER):
        manual(tenant_a, "1000", "3000", 10_000_00, day=date(2026, 10, 1), reference="cap")
        manual(tenant_a, "6100", "1000", 1_500_00, day=date(2026, 10, 2), reference="rent")
        ledger.post_day(location=tenant_a.location, day=D)
    return tenant_a


@freeze_time(LATER)
def test_fin06_report_shapes_and_identities(
    booked, client_for, django_assert_max_num_queries
) -> None:
    c = client_for(booked.user("owner"))
    with django_assert_max_num_queries(12):
        tb = c.get(base(booked) + "/reports/trial-balance?as_of=2026-10-06").json()
    assert set(tb) == {"as_of", "currency", "rows", "total_debit", "total_credit", "balanced"}
    assert set(tb["rows"][0]) == {"account_id", "code", "name", "type", "debit", "credit"}
    assert tb["balanced"] is True and tb["total_debit"] == tb["total_credit"] > 0

    with django_assert_max_num_queries(12):
        pl = c.get(base(booked) + "/reports/profit-loss?start=2026-10-01&end=2026-10-31").json()
    assert set(pl) == {
        "start",
        "end",
        "currency",
        "revenue",
        "total_revenue",
        "cogs",
        "total_cogs",
        "gross_profit",
        "expenses",
        "total_expenses",
        "net_income",
    }
    assert set(pl["revenue"][0]) == {"account_id", "code", "name", "amount"}
    assert pl["total_expenses"] == 1_500_00
    assert pl["net_income"] == pl["total_revenue"] - pl["total_cogs"] - pl["total_expenses"]

    with django_assert_max_num_queries(12):
        bs = c.get(base(booked) + "/reports/balance-sheet?as_of=2026-10-31").json()
    assert set(bs) == {
        "as_of",
        "currency",
        "assets",
        "total_assets",
        "liabilities",
        "total_liabilities",
        "equity",
        "current_earnings",
        "total_equity",
        "total_liabilities_and_equity",
        "balanced",
    }
    assert bs["balanced"] and bs["total_assets"] == bs["total_liabilities_and_equity"]
    assert bs["current_earnings"] == pl["net_income"]
    assert bs["total_equity"] == 10_000_00 + pl["net_income"]
    for key in ("total_debit", "total_revenue", "net_income", "total_assets", "current_earnings"):
        assert isinstance(tb.get(key, pl.get(key, bs.get(key))), int)

    cash = next(r for r in tb["rows"] if r["code"] == "1000")
    with django_assert_max_num_queries(12):
        gl = c.get(
            base(booked) + f"/reports/general-ledger?account={cash['account_id']}"
            "&start=2026-10-01&end=2026-10-31&page_size=2"
        ).json()
    assert set(gl) == {
        "account",
        "start",
        "end",
        "currency",
        "opening_balance",
        "closing_balance",
        "total_debit",
        "total_credit",
        "count",
        "page",
        "page_size",
        "rows",
    }
    assert set(gl["rows"][0]) == {
        "entry_id",
        "entry_date",
        "reference",
        "source",
        "memo",
        "line_memo",
        "debit",
        "credit",
        "balance",
    }
    assert gl["count"] == 3 and len(gl["rows"]) == 2 and gl["closing_balance"] == cash["debit"]
    assert gl["account"]["code"] == "1000" and gl["opening_balance"] == 0
    page2 = c.get(
        base(booked) + f"/reports/general-ledger?account={cash['account_id']}"
        "&start=2026-10-01&end=2026-10-31&page_size=2&page=2"
    ).json()
    assert len(page2["rows"]) == 1 and page2["rows"][-1]["balance"] == gl["closing_balance"]


@freeze_time(LATER)
def test_fin06_reports_default_to_today_and_validate_input(tenant_a, client_for) -> None:
    c = client_for(tenant_a.user("owner"))
    assert c.get(base(tenant_a) + "/reports/trial-balance").json()["as_of"] == "2026-10-06"
    pl = c.get(base(tenant_a) + "/reports/profit-loss").json()
    assert (pl["start"], pl["end"]) == ("2026-10-01", "2026-10-06")
    assert c.get(base(tenant_a) + "/reports/trial-balance?as_of=nope").status_code == 400
    assert (
        c.get(base(tenant_a) + "/reports/profit-loss?start=2026-10-09&end=2026-10-01").status_code
        == 400
    )
    assert c.get(base(tenant_a) + "/reports/general-ledger").status_code == 400
    assert (
        c.get(base(tenant_a) + f"/reports/general-ledger?account={uuid.uuid4()}").status_code == 404
    )


@freeze_time(LATER)
def test_fin06_every_report_exports_csv(booked, client_for) -> None:
    c = client_for(booked.user("gm"))
    cash = chart(booked)["1000"]
    for path, header in (
        ("/reports/trial-balance?as_of=2026-10-06&export=csv", "code,account,type,debit,credit"),
        ("/reports/profit-loss?start=2026-10-01&end=2026-10-31&export=csv", "section,code"),
        ("/reports/balance-sheet?as_of=2026-10-06&export=csv", "section,code"),
        (
            f"/reports/general-ledger?account={cash.id}&start=2026-10-01&end=2026-10-31&export=csv",
            "date,reference,memo,line_memo,debit,credit,balance",
        ),
    ):
        r = c.get(base(booked) + path)
        assert r.status_code == 200, path
        assert r["Content-Type"].startswith("text/csv")
        assert "attachment" in r["Content-Disposition"] and r["Cache-Control"] == "no-store"
        assert r.content.decode().splitlines()[0].startswith(header), path


@freeze_time(LATER)
def test_fin06_entries_list_stays_within_a_query_budget(
    tenant_a, client_for, django_assert_max_num_queries
) -> None:
    for i in range(12):
        manual(tenant_a, "6900", "1000", 100 + i, reference=f"q{i}")
    c = client_for(tenant_a.user("owner"))
    with django_assert_max_num_queries(10):
        r = c.get(base(tenant_a) + "/entries?page_size=50")
    assert r.json()["count"] == 12 and len(r.json()["results"]) == 12
