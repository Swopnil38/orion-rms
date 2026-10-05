"""Staff API: permissions (allowed and denied), shapes, and staff-only visibility."""

from __future__ import annotations

import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from freezegun import freeze_time

from apps.staff import services

from .factories import WEEK, shift, wage

pytestmark = pytest.mark.django_db


def base(tenant):  # type: ignore[no-untyped-def]
    return f"/api/v1/locations/{tenant.location.id}/staff"


def idem():  # type: ignore[no-untyped-def]
    return {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}


def test_stf01_wages_visible_to_gm_hidden_from_shift_manager(tenant_a, client_for) -> None:
    wage(tenant_a, "server", 1500)
    gm = client_for(tenant_a.user("gm")).get(f"{base(tenant_a)}/employees")
    assert gm.status_code == 200
    server = next(r for r in gm.json() if r["user_id"] == tenant_a.user("server").pk)
    assert server["wage_rates"][0]["hourly_rate"] == {"amount": 1500, "currency": "USD"}
    # The public id lets owners act on a person (MFA reset) without exposing the integer key.
    assert server["public_id"] == str(tenant_a.user("server").public_id)
    sm = client_for(tenant_a.user("shift_manager")).get(f"{base(tenant_a)}/employees")
    assert all(r["wage_rates"] is None for r in sm.json())
    denied = client_for(tenant_a.user("shift_manager")).post(
        f"{base(tenant_a)}/employees/{tenant_a.user('server').pk}/wages",
        {"role": "server", "hourly_rate": 1600, "effective_from": "2026-10-05"},
        format="json",
        **idem(),
    )
    assert denied.status_code == 403
    assert client_for(tenant_a.user("server")).get(f"{base(tenant_a)}/employees").status_code == 403


def test_stf01_document_upload_and_download_roundtrip(tenant_a, client_for) -> None:
    gm = client_for(tenant_a.user("gm"))
    uid = tenant_a.user("cook").pk
    upload = gm.post(
        f"{base(tenant_a)}/employees/{uid}/documents",
        {"file": SimpleUploadedFile("w4.pdf", b"%PDF-secret", content_type="application/pdf")},
        format="multipart",
        **idem(),
    )
    assert upload.status_code == 201, upload.content
    doc_id = upload.json()["id"]
    got = gm.get(f"{base(tenant_a)}/documents/{doc_id}")
    assert got.status_code == 200 and got.content == b"%PDF-secret"
    assert got["Cache-Control"] == "no-store"
    sm = client_for(tenant_a.user("shift_manager"))
    assert sm.get(f"{base(tenant_a)}/documents/{doc_id}").status_code == 403


def test_stf01_employee_of_other_org_is_404(tenant_a, tenant_b, client_for) -> None:
    gm = client_for(tenant_a.user("gm"))
    r = gm.get(f"{base(tenant_a)}/employees/{tenant_b.user('server').pk}")
    assert r.status_code == 404


@freeze_time("2026-10-01 13:00:00")
def test_stf03_staff_see_only_published_shifts_without_costs(tenant_a, client_for) -> None:
    wage(tenant_a, "server", 1500)
    shift(tenant_a, "server", 0, 17, 22)
    server = client_for(tenant_a.user("server"))
    r = server.get(f"{base(tenant_a)}/schedule", {"week": WEEK.isoformat()})
    assert r.status_code == 200
    assert r.json()["shifts"] == [] and r.json()["labor_cost"] is None
    gm = client_for(tenant_a.user("gm"))
    full = gm.get(f"{base(tenant_a)}/schedule", {"week": WEEK.isoformat()}).json()
    assert full["labor_cost"] == {"amount": 7500, "currency": "USD"}
    assert full["shifts"][0]["status"] == "draft"
    pub = gm.post(
        f"{base(tenant_a)}/schedule/publish", {"week": WEEK.isoformat()}, format="json", **idem()
    )
    assert pub.status_code == 200 and pub.json()["published_at"]
    r = server.get(f"{base(tenant_a)}/schedule", {"week": WEEK.isoformat()})
    assert len(r.json()["shifts"]) == 1
    denied = server.post(
        f"{base(tenant_a)}/schedule/publish", {"week": WEEK.isoformat()}, format="json", **idem()
    )
    assert denied.status_code == 403


@freeze_time("2026-10-01 13:00:00")
def test_stf03_shift_create_reports_conflicts(tenant_a, client_for) -> None:
    gm = client_for(tenant_a.user("gm"))
    body = {
        "user_id": tenant_a.user("server").pk,
        "role": "server",
        "starts_at": "2026-10-05T15:00:00-04:00",
        "ends_at": "2026-10-05T20:00:00-04:00",
    }
    assert gm.post(f"{base(tenant_a)}/shifts", body, format="json", **idem()).status_code == 201
    body["starts_at"] = "2026-10-05T19:00:00-04:00"
    body["ends_at"] = "2026-10-05T23:00:00-04:00"
    assert gm.post(f"{base(tenant_a)}/shifts", body, format="json", **idem()).status_code == 201
    week = gm.get(f"{base(tenant_a)}/schedule", {"week": WEEK.isoformat()}).json()
    assert all(s["conflicts"] == ["overlap"] for s in week["shifts"])


def test_stf02_time_off_list_scopes(tenant_a, client_for) -> None:
    server = client_for(tenant_a.user("server"))
    made = server.post(
        f"{base(tenant_a)}/time-off",
        {"starts_on": "2026-10-10", "ends_on": "2026-10-11"},
        format="json",
        **idem(),
    )
    assert made.status_code == 201
    assert server.get(f"{base(tenant_a)}/time-off", {"all": "true"}).status_code == 403
    assert len(client_for(tenant_a.user("cook")).get(f"{base(tenant_a)}/time-off").json()) == 0
    everyone = client_for(tenant_a.user("gm")).get(f"{base(tenant_a)}/time-off", {"all": "true"})
    assert len(everyone.json()) == 1
    decide = f"{base(tenant_a)}/time-off/{made.json()['id']}/decide"
    assert server.post(decide, {"approve": True}, format="json", **idem()).status_code == 403
    ok = client_for(tenant_a.user("gm")).post(decide, {"approve": True}, format="json", **idem())
    assert ok.json()["status"] == "approved"


def test_stf05_clock_endpoint_round_trip(tenant_a, client_for) -> None:
    with freeze_time("2026-10-01 12:00:00"):
        shift(tenant_a, "cook", 0, 9, 17)
        services.publish_week(
            location=tenant_a.location, week_start=WEEK, actor=tenant_a.user("gm")
        )
    url = f"{base(tenant_a)}/clock"

    def punch(action: str, when: str):  # type: ignore[no-untyped-def]
        with freeze_time(when):  # sessions have an idle timeout, so sign in at punch time
            return client_for(tenant_a.user("cook")).post(
                url, {"action": action}, format="json", **idem()
            )

    r = punch("in", "2026-10-05 13:00:00")
    assert r.status_code == 200, r.content
    assert r.json()["clocked_in"]["role"] == "cook"
    assert punch("in", "2026-10-05 13:01:00").status_code == 409
    assert punch("break_start", "2026-10-05 17:00:00").json()["on_break"] is True
    assert punch("break_end", "2026-10-05 17:30:00").json()["on_break"] is False
    assert punch("out", "2026-10-05 21:00:00").json()["clocked_in"] is None
    with freeze_time("2026-10-05 21:05:00"):
        sheet = client_for(tenant_a.user("shift_manager")).get(
            f"{base(tenant_a)}/timesheet", {"week": WEEK.isoformat()}
        )
        assert sheet.status_code == 200
        assert sheet.json()[0]["regular_minutes"] == 8 * 60 - 30
        cook = client_for(tenant_a.user("cook"))
        assert cook.get(f"{base(tenant_a)}/timesheet").status_code == 403


def test_stf05_time_entry_edit_needs_permission_and_reason(tenant_a, client_for) -> None:
    sm = client_for(tenant_a.user("shift_manager"))
    added = sm.post(
        f"{base(tenant_a)}/time-entries",
        {
            "user_id": tenant_a.user("cook").pk,
            "role": "cook",
            "clock_in": "2026-10-05T09:00:00-04:00",
            "clock_out": "2026-10-05T17:00:00-04:00",
            "reason": "Missed punch",
        },
        format="json",
        **idem(),
    )
    assert added.status_code == 201, added.content
    url = f"{base(tenant_a)}/time-entries/{added.json()['id']}"
    no_reason = sm.patch(url, {"clock_out": "2026-10-05T18:00:00-04:00"}, format="json", **idem())
    assert no_reason.status_code == 400
    cook = client_for(tenant_a.user("cook"))
    denied = cook.patch(url, {"reason": "x"}, format="json", **idem())
    assert denied.status_code == 403
    ok = sm.patch(
        url, {"clock_out": "2026-10-05T18:00:00-04:00", "reason": "Late"}, format="json", **idem()
    )
    assert ok.status_code == 200 and ok.json()["edited"] is True


@freeze_time("2026-10-01 13:00:00")
def test_stf04_swap_through_api(tenant_a, client_for) -> None:
    s = shift(tenant_a, None, 1, 17, 22)
    services.publish_week(location=tenant_a.location, week_start=WEEK, actor=tenant_a.user("gm"))
    server = client_for(tenant_a.user("server"))
    claimed = server.post(f"{base(tenant_a)}/shifts/{s.id}/claim", {}, format="json", **idem())
    assert claimed.status_code == 201
    swap_id = claimed.json()["id"]
    assert len(server.get(f"{base(tenant_a)}/swaps").json()) == 1
    url = f"{base(tenant_a)}/swaps/{swap_id}/decide"
    assert server.post(url, {"approve": True}, format="json", **idem()).status_code == 403
    ok = client_for(tenant_a.user("gm")).post(url, {"approve": True}, format="json", **idem())
    assert ok.json()["status"] == "approved"
