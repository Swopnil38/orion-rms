"""Reporting API: permissions (allowed and denied), formats and parameters."""

from __future__ import annotations

import pytest
from freezegun import freeze_time

pytestmark = pytest.mark.django_db


def base(tenant):  # type: ignore[no-untyped-def]
    return f"/api/v1/locations/{tenant.location.id}/reports"


@freeze_time("2026-10-05 20:00:00")
def test_fin01_eod_json_csv_pdf_for_managers_only(tenant_a, client_for) -> None:
    sm = client_for(tenant_a.user("shift_manager"))
    r = sm.get(f"{base(tenant_a)}/eod", {"day": "2026-10-05"})
    assert r.status_code == 200
    assert r.json()["totals"]["net"] == {"amount": 0, "currency": "USD"}
    csv = sm.get(f"{base(tenant_a)}/eod.csv", {"day": "2026-10-05", "section": "tender"})
    assert csv.status_code == 200 and csv["Content-Type"].startswith("text/csv")
    assert csv.content.startswith(b"tender,payments")
    pdf = sm.get(f"{base(tenant_a)}/eod.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert sm.get(f"{base(tenant_a)}/eod.csv", {"section": "nope"}).status_code == 400
    assert sm.get(f"{base(tenant_a)}/eod", {"day": "05/10"}).status_code == 400
    server = client_for(tenant_a.user("server"))
    for path in ("eod", "eod.csv", "eod.pdf", "dashboard", "tips"):
        assert server.get(f"{base(tenant_a)}/{path}").status_code == 403, path


@freeze_time("2026-10-05 20:00:00")
def test_fin01_shift_report_is_own_unless_manager(tenant_a, client_for) -> None:
    server = client_for(tenant_a.user("server"))
    mine = server.get(f"{base(tenant_a)}/shift")
    assert mine.status_code == 200 and mine.json()["user_id"] == tenant_a.user("server").pk
    other = {"user_id": tenant_a.user("cashier").pk}
    assert server.get(f"{base(tenant_a)}/shift", other).status_code == 403
    sm = client_for(tenant_a.user("shift_manager"))
    assert sm.get(f"{base(tenant_a)}/shift", other).json()["user_id"] == other["user_id"]


def test_fin01_shift_report_other_org_user_is_404(tenant_a, tenant_b, client_for) -> None:
    sm = client_for(tenant_a.user("shift_manager"))
    r = sm.get(f"{base(tenant_a)}/shift", {"user_id": tenant_b.user("server").pk})
    assert r.status_code == 404


@freeze_time("2026-10-05 20:00:00")
def test_fin02_dashboard_shape(tenant_a, client_for) -> None:
    body = client_for(tenant_a.user("gm")).get(f"{base(tenant_a)}/dashboard").json()
    assert body["business_day"] == "2026-10-05"
    assert set(body["today"]) >= {"net_sales", "covers", "open_checks", "labor_percent_bp"}
    assert body["top_items"] == [] and body["eighty_sixed"] == []


def test_stf06_payroll_export_needs_wages_permission(tenant_a, client_for) -> None:
    url = f"{base(tenant_a)}/payroll.csv"
    params = {"week": "2026-10-05", "preset": "gusto"}
    assert client_for(tenant_a.user("shift_manager")).get(url, params).status_code == 403
    gm = client_for(tenant_a.user("gm"))
    r = gm.get(url, params)
    assert r.status_code == 200 and r.content.startswith(b"first_name,last_name")
    assert gm.get(url, {"week": "2026-10-06"}).status_code == 400  # not a Monday
    assert gm.get(url, {"preset": "paychex"}).status_code == 400


def test_stf06_tips_json_and_csv(tenant_a, client_for) -> None:
    gm = client_for(tenant_a.user("gm"))
    body = gm.get(f"{base(tenant_a)}/tips", {"week": "2026-10-05"}).json()
    assert body["method"] == "none" and body["pool"]["amount"] == 0
    r = gm.get(f"{base(tenant_a)}/tips", {"week": "2026-10-05", "export": "csv"})
    assert r.content.startswith(b"name,role,hours")
