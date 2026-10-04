"""Payments API: shapes, permissions, isolation, replay, webhooks, blind close."""

import json
import uuid

import pytest
from django.conf import settings

from apps.integrations import registry
from apps.integrations.stripe_gateway import Intent, sign
from apps.menu.tests.factories import make_menu
from apps.orders.tests.factories import pin_for

from .factories import open_drawer, ready_check

pytestmark = pytest.mark.django_db


def url(tenant, path: str) -> str:
    return f"/api/v1/locations/{tenant.location.id}/{path}"


def key() -> dict[str, str]:
    return {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}


@pytest.fixture
def menu(tenant_a):
    return make_menu(tenant_a)


def test_card_payment_over_api_and_replay(tenant_a, menu, client_for) -> None:
    check = ready_check(tenant_a, menu)
    client = client_for(tenant_a.user("server"))
    body = {"tender": "card", "amount": 973, "tip": 150, "reader_id": "tmr_1"}
    headers = key()
    r1 = client.post(url(tenant_a, f"checks/{check.id}/payments"), body, format="json", **headers)
    r2 = client.post(url(tenant_a, f"checks/{check.id}/payments"), body, format="json", **headers)
    assert r1.status_code == 201, r1.content
    assert r1.json() == r2.json()
    assert r1.json()["status"] == "succeeded"
    assert r1.json()["amount"] == {"amount": 973, "currency": "USD"}
    summary = client.get(url(tenant_a, f"checks/{check.id}/payments")).json()
    assert summary["balance_due"]["amount"] == 0
    assert len(summary["payments"]) == 1
    assert [t["percent_bp"] for t in summary["tip_options"]] == [1800, 2000, 2200]


def test_card_needs_reader_and_cash_needs_tendered(tenant_a, menu, client_for) -> None:
    check = ready_check(tenant_a, menu)
    client = client_for(tenant_a.user("server"))
    r = client.post(
        url(tenant_a, f"checks/{check.id}/payments"),
        {"tender": "card", "amount": 100},
        format="json",
        **key(),
    )
    assert r.status_code == 400 and "reader_id" in r.json()["error"]["fields"]
    r = client.post(
        url(tenant_a, f"checks/{check.id}/payments"),
        {"tender": "cash", "amount": 100},
        format="json",
        **key(),
    )
    assert r.status_code == 400 and "tendered" in r.json()["error"]["fields"]


def test_overpayment_is_422(tenant_a, menu, client_for) -> None:
    check = ready_check(tenant_a, menu)
    r = client_for(tenant_a.user("server")).post(
        url(tenant_a, f"checks/{check.id}/payments"),
        {"tender": "card", "amount": 99999, "reader_id": "tmr_1"},
        format="json",
        **key(),
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "overpayment"


def test_host_cannot_take_payment(tenant_a, menu, client_for) -> None:
    check = ready_check(tenant_a, menu)
    r = client_for(tenant_a.user("host")).post(
        url(tenant_a, f"checks/{check.id}/payments"),
        {"tender": "card", "amount": 100, "reader_id": "tmr_1"},
        format="json",
        **key(),
    )
    assert r.status_code == 403


def test_refund_with_manager_pin_over_api(tenant_a, menu, client_for) -> None:
    check = ready_check(tenant_a, menu)
    client = client_for(tenant_a.user("server"))
    payment = client.post(
        url(tenant_a, f"checks/{check.id}/payments"),
        {"tender": "card", "amount": 973, "reader_id": "tmr_1"},
        format="json",
        **key(),
    ).json()
    refund_url = url(tenant_a, f"payments/{payment['id']}/refunds")
    r = client.post(refund_url, {"amount": 200, "reason": "Late"}, format="json", **key())
    assert r.status_code == 403 and r.json()["error"]["code"] == "approval_required"
    token = client.post(
        url(tenant_a, "approvals"),
        {"pin": pin_for("gm"), "action": "payments.refund"},
        format="json",
    ).json()["token"]
    r = client.post(
        refund_url,
        {"amount": 200, "reason": "Late", "approval_token": token},
        format="json",
        **key(),
    )
    assert r.status_code == 201, r.content
    assert r.json()["status"] == "succeeded"


def test_blind_close_hides_variance_from_cashier(tenant_a, client_for) -> None:
    session = open_drawer(tenant_a, 10_000)
    cashier = client_for(tenant_a.user("cashier"))
    listing = cashier.get(url(tenant_a, "drawer-sessions")).json()
    assert listing[0]["expected_cash"] is None
    r = cashier.post(
        url(tenant_a, f"drawer-sessions/{session.id}/close"),
        {"counted_cash": 9_900},
        format="json",
        **key(),
    )
    assert r.status_code == 200, r.content
    assert r.json()["over_short"] is None and r.json()["counted_cash"]["amount"] == 9_900
    manager = client_for(tenant_a.user("shift_manager")).get(url(tenant_a, "drawer-sessions"))
    assert manager.json()[0]["over_short"] == {"amount": -100, "currency": "USD"}
    assert cashier.get(url(tenant_a, f"drawer-sessions/{session.id}/movements")).status_code == 403


def test_open_drawer_and_pay_out_over_api(tenant_a, client_for) -> None:
    gm = client_for(tenant_a.user("gm"))
    drawer = gm.post(url(tenant_a, "drawers"), {"name": "Bar"}, format="json").json()
    session = gm.post(
        url(tenant_a, f"drawers/{drawer['id']}/open"),
        {"opening_float": 15_000},
        format="json",
        **key(),
    ).json()
    assert session["expected_cash"]["amount"] == 15_000
    r = gm.post(
        url(tenant_a, f"drawer-sessions/{session['id']}/movements"),
        {"kind": "pay_out", "amount": 2_000, "reason": "Ice delivery"},
        format="json",
        **key(),
    )
    assert r.status_code == 201 and r.json()["amount"]["amount"] == -2_000
    assert client_for(tenant_a.user("server")).get(url(tenant_a, "drawers")).status_code == 403


def test_split_and_receipt(tenant_a, menu, client_for) -> None:
    check = ready_check(tenant_a, menu)
    client = client_for(tenant_a.user("server"))
    parts = client.get(url(tenant_a, f"checks/{check.id}/split?by=even&ways=3")).json()
    assert sum(p["amount"]["amount"] for p in parts) == 973
    assert client.get(url(tenant_a, f"checks/{check.id}/split?by=bogus")).status_code == 400
    receipt = client.get(url(tenant_a, f"checks/{check.id}/receipt")).json()
    assert receipt["total"]["amount"] == 973 and "Soda" in receipt["text"]
    r = client.post(
        url(tenant_a, f"checks/{check.id}/receipt/email"),
        {"email": "guest@example.com"},
        format="json",
    )
    assert r.status_code == 200 and r.json() == {"queued": True}


def test_other_org_cannot_touch_payments_or_drawers(tenant_a, tenant_b, menu, client_for) -> None:
    session = open_drawer(tenant_a)
    check = ready_check(tenant_a, menu)
    client = client_for(tenant_a.user("server"))
    payment = client.post(
        url(tenant_a, f"checks/{check.id}/payments"),
        {"tender": "card", "amount": 100, "reader_id": "tmr_1"},
        format="json",
        **key(),
    ).json()
    intruder = client_for(tenant_b.user("owner"))
    r = intruder.post(
        url(tenant_b, f"payments/{payment['id']}/refunds"),
        {"amount": 100, "reason": "x"},
        format="json",
        **key(),
    )
    assert r.status_code == 404
    r = intruder.post(
        url(tenant_b, f"drawer-sessions/{session.id}/close"),
        {"counted_cash": 0},
        format="json",
        **key(),
    )
    assert r.status_code == 404
    assert intruder.get(url(tenant_b, f"checks/{check.id}/payments")).status_code == 404
    assert intruder.get(url(tenant_b, f"checks/{check.id}/receipt")).status_code == 404


# --- Stripe webhook ----------------------------------------------------------------------------


def _event(intent_id: str, event_id: str = "evt_test_1") -> bytes:
    return json.dumps(
        {"id": event_id, "type": "payment_intent.succeeded", "data": {"object": {"id": intent_id}}}
    ).encode()


def test_stripe_webhook_verifies_and_is_idempotent(
    tenant_a, menu, api, monkeypatch, django_capture_on_commit_callbacks
) -> None:
    check = ready_check(tenant_a, menu)
    monkeypatch.setattr(
        registry.fake_gateway(),
        "process_on_reader",
        lambda **kw: Intent(id=kw["intent_id"], status="processing"),
    )
    from apps.payments import services

    pending = services.start_card_payment(
        location=tenant_a.location,
        check_id=check.id,
        amount=check.total,
        actor=tenant_a.user("server"),
        reader_id="tmr_1",
    )
    payload = _event(pending.provider_intent_id)
    bad = api.post(
        "/api/v1/webhooks/stripe",
        payload,
        content_type="application/json",
        HTTP_STRIPE_SIGNATURE="t=1,v1=nope",
    )
    assert bad.status_code == 403
    signature = sign(payload, settings.ORION_FAKE_WEBHOOK_SECRET)
    for _ in range(2):
        with django_capture_on_commit_callbacks(execute=True):
            r = api.post(
                "/api/v1/webhooks/stripe",
                payload,
                content_type="application/json",
                HTTP_STRIPE_SIGNATURE=signature,
            )
        assert r.status_code == 200
    pending.refresh_from_db()
    assert pending.status == "succeeded"
    from apps.payments.models import PaymentEntry

    assert PaymentEntry.objects.filter(payment=pending).count() == 1


def test_stale_webhook_signature_is_rejected(api) -> None:
    payload = _event("pi_x")
    old = sign(payload, settings.ORION_FAKE_WEBHOOK_SECRET, timestamp=1_000_000)
    r = api.post(
        "/api/v1/webhooks/stripe",
        payload,
        content_type="application/json",
        HTTP_STRIPE_SIGNATURE=old,
    )
    assert r.status_code == 403
