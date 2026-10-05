"""INT-10 outbound webhooks: HMAC signatures, idempotent events, backoff retries, delivery log."""

from __future__ import annotations

import json
import time
from datetime import timedelta

import pytest
from freezegun import freeze_time

from apps.core import errors
from apps.core.ids import uuid7
from apps.core.models import IdempotencyRecord
from apps.integrations.outbound_webhooks import is_public_host
from apps.orders import services as orders
from apps.payments import services as payments
from apps.payments.tests.factories import open_drawer, ready_check
from apps.publicapi import services, tasks
from apps.publicapi.models import DeliveryStatus, WebhookAttempt, WebhookDelivery

from .conftest import HOOK

pytestmark = pytest.mark.django_db


def mgmt(tenant) -> str:  # type: ignore[no-untyped-def]
    return f"/api/v1/locations/{tenant.location.id}"


def close_a_check(tenant, menu, capture):  # type: ignore[no-untyped-def]
    open_drawer(tenant)
    with capture(execute=True):
        check = ready_check(tenant, menu)
        payments.pay_cash(
            location=tenant.location,
            check_id=check.id,
            amount=int(check.total),
            tendered=int(check.total),
            actor=tenant.user("cashier"),
        )
        return orders.close_check(check=check, actor=tenant.user("server"))


# --- Endpoints -----------------------------------------------------------------------------------


def test_int10_endpoint_secret_is_shown_once_and_stored_encrypted(tenant_a, client_for) -> None:
    c = client_for(tenant_a.user("owner"))
    r = c.post(
        mgmt(tenant_a) + "/webhook-endpoints",
        {"url": HOOK, "event_types": ["check.closed"], "description": "ERP"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="e-1",
    )
    assert r.status_code == 201
    secret = r.json()["secret"]
    assert secret.startswith("whsec_") and not IdempotencyRecord.objects.filter(key="e-1").exists()
    from apps.publicapi.models import WebhookEndpoint

    row = WebhookEndpoint.objects.get()
    assert secret not in row.secret_encrypted and services.endpoint_secret(row) == secret
    assert "secret" not in c.get(mgmt(tenant_a) + "/webhook-endpoints").json()[0]
    rotated = c.post(
        mgmt(tenant_a) + f"/webhook-endpoints/{row.id}/rotate-secret", {}, format="json"
    )
    assert rotated.json()["secret"] != secret
    row.refresh_from_db()
    assert services.endpoint_secret(row) == rotated.json()["secret"]


@pytest.mark.parametrize(
    "url",
    [
        "http://hooks.example.test/x",
        "ftp://hooks.example.test/x",
        "https://localhost/x",
        "https://127.0.0.1/x",
        "https://10.0.0.5/x",
        "https://169.254.169.254/latest",
        "https://[::1]/x",
        "https://user:pw@hooks.example.test/x",
        "https://printer.local/x",
        "not a url",
    ],
)
def test_int10_endpoint_urls_must_be_public_https(tenant_a, client_for, url) -> None:
    r = client_for(tenant_a.user("owner")).post(
        mgmt(tenant_a) + "/webhook-endpoints",
        {"url": url, "event_types": ["check.closed"]},
        format="json",
    )
    assert r.status_code == 400, url


def test_int10_endpoint_event_types_are_validated(tenant_a, client_for) -> None:
    c = client_for(tenant_a.user("owner"))
    url = mgmt(tenant_a) + "/webhook-endpoints"
    assert c.post(url, {"url": HOOK, "event_types": []}, format="json").status_code == 400
    assert (
        c.post(url, {"url": HOOK, "event_types": ["user.deleted"]}, format="json").status_code
        == 400
    )


def test_int10_live_transport_refuses_private_targets() -> None:
    assert is_public_host("localhost") is False
    assert is_public_host("127.0.0.1") is False


def test_int10_update_and_delete_endpoint(tenant_a, endpoint, client_for) -> None:
    c = client_for(tenant_a.user("owner"))
    url = mgmt(tenant_a) + f"/webhook-endpoints/{endpoint.id}"
    r = c.patch(url, {"event_types": ["payment.succeeded"], "is_active": False}, format="json")
    assert r.status_code == 200 and r.json()["event_types"] == ["payment.succeeded"]
    assert r.json()["is_active"] is False
    assert c.patch(url, {"url": "http://x.test"}, format="json").status_code == 400
    assert c.delete(url).status_code == 204
    assert c.get(mgmt(tenant_a) + "/webhook-endpoints").json() == []
    assert c.delete(url).status_code == 404


# --- Signing -------------------------------------------------------------------------------------


def test_int10_signature_verifies_and_rejects_tampering_and_stale_timestamps() -> None:
    body = b'{"id":"1"}'
    now = int(time.time())
    header = f"t={now},v1={services.sign('s3cret', now, body)}"
    assert services.verify_signature(secret="s3cret", header=header, body=body)
    assert not services.verify_signature(secret="other", header=header, body=body)
    assert not services.verify_signature(secret="s3cret", header=header, body=body + b" ")
    assert not services.verify_signature(secret="s3cret", header="garbage", body=body)
    old = now - 3600
    stale = f"t={old},v1={services.sign('s3cret', old, body)}"
    assert not services.verify_signature(secret="s3cret", header=stale, body=body)


def test_int10_check_closed_is_delivered_signed_with_a_stable_event_id(
    tenant_a, menu, endpoint, transport, django_capture_on_commit_callbacks
) -> None:
    closed = close_a_check(tenant_a, menu, django_capture_on_commit_callbacks)
    sent = [s for s in transport.sent if s.headers["Orion-Event-Type"] == "check.closed"]
    assert len(sent) == 1
    s = sent[0]
    assert s.url == HOOK
    assert services.verify_signature(
        secret=endpoint.plain_secret, header=s.headers["Orion-Signature"], body=s.body
    )
    envelope = json.loads(s.body)
    assert envelope["id"] == s.headers["Orion-Event-Id"] and envelope["type"] == "check.closed"
    assert envelope["organization_id"] == str(tenant_a.org.id)
    assert envelope["data"] == {
        "location_id": str(tenant_a.location.id),
        "check_id": str(closed.id),
        "total": int(closed.total),
    }
    # The payment event went out too, with money as integer minor units.
    paid = [x for x in transport.sent if x.headers["Orion-Event-Type"] == "payment.succeeded"]
    assert json.loads(paid[0].body)["data"]["amount"] == int(closed.total)
    delivery = WebhookDelivery.objects.get(event_type="check.closed")
    assert delivery.status == DeliveryStatus.DELIVERED and delivery.attempts == 1


def test_int10_replayed_event_creates_and_sends_one_delivery(tenant_a, endpoint, transport) -> None:
    event_id = uuid7()
    first = services.queue_event(
        organization_id=tenant_a.org.id, event_type="check.closed", event_id=event_id, data={"a": 1}
    )
    again = services.queue_event(
        organization_id=tenant_a.org.id, event_type="check.closed", event_id=event_id, data={"a": 1}
    )
    assert len(first) == 1 and again == []
    for _ in range(3):
        tasks.deliver_webhook(str(first[0]))  # a re-run of the task never re-sends
    assert len(transport.sent) == 1 and WebhookDelivery.objects.count() == 1


def test_int10_only_subscribed_active_endpoints_of_the_same_org_receive_events(
    tenant_a, tenant_b, endpoint, transport
) -> None:
    other_org, _ = services.create_endpoint(
        organization=tenant_b.org,
        url="https://b.example.test/hook",
        event_types=["check.closed"],
        actor=tenant_b.user("owner"),
    )
    narrow, _ = services.create_endpoint(
        organization=tenant_a.org,
        url="https://narrow.example.test/hook",
        event_types=["payment.refunded"],
        actor=tenant_a.user("owner"),
    )
    off, _ = services.create_endpoint(
        organization=tenant_a.org,
        url="https://off.example.test/hook",
        event_types=["check.closed"],
        actor=tenant_a.user("owner"),
    )
    services.update_endpoint(endpoint=off, data={"is_active": False}, actor=tenant_a.user("owner"))
    ids = services.queue_event(
        organization_id=tenant_a.org.id, event_type="check.closed", event_id=uuid7(), data={}
    )
    for i in ids:
        tasks.deliver_webhook(str(i))
    assert [s.url for s in transport.sent] == [HOOK]
    assert other_org and narrow


# --- Retries and the delivery log ----------------------------------------------------------------


def test_int10_failed_delivery_retries_with_backoff_then_succeeds(
    tenant_a, endpoint, transport
) -> None:
    transport.respond[HOOK] = 500
    with freeze_time("2026-10-05 12:00:00") as clock:
        (delivery_id,) = services.queue_event(
            organization_id=tenant_a.org.id, event_type="check.closed", event_id=uuid7(), data={}
        )
        tasks.deliver_webhook(str(delivery_id))
        d = WebhookDelivery.objects.get(pk=delivery_id)
        assert d.status == DeliveryStatus.FAILED and d.attempts == 1 and d.last_status_code == 500
        assert d.next_attempt_at == d.updated_at + timedelta(seconds=30)
        assert tasks.retry_due_deliveries() == 0  # not due yet
        clock.tick(timedelta(seconds=31))
        transport.respond[HOOK] = 200
        assert tasks.retry_due_deliveries() == 1
    d.refresh_from_db()
    assert d.status == DeliveryStatus.DELIVERED and d.attempts == 2 and d.delivered_at
    attempts = list(WebhookAttempt.objects.filter(delivery=d).order_by("number"))
    assert [(a.number, a.status_code) for a in attempts] == [(1, 500), (2, 200)]
    # Same event id and body on every attempt, so receivers can deduplicate.
    assert len({s.headers["Orion-Event-Id"] for s in transport.sent}) == 1


def test_int10_unreachable_target_is_logged_and_backs_off_exponentially(
    tenant_a, endpoint, transport
) -> None:
    transport.unreachable.add(HOOK)
    with freeze_time("2026-10-05 12:00:00") as clock:
        (delivery_id,) = services.queue_event(
            organization_id=tenant_a.org.id, event_type="check.closed", event_id=uuid7(), data={}
        )
        waits = []
        for _ in range(services.MAX_ATTEMPTS):
            d = services.attempt_delivery(delivery_id, force=True)
            waits.append(
                int((d.next_attempt_at - d.updated_at).total_seconds())
                if d.next_attempt_at
                else None
            )
            clock.tick(timedelta(days=2))
    assert waits == [*services.BACKOFF_SECONDS, None]
    assert waits[1:5] == sorted(waits[1:5])  # growing
    d.refresh_from_db()
    assert d.status == DeliveryStatus.DEAD and d.attempts == services.MAX_ATTEMPTS
    assert d.last_error == "connection refused"
    # A given-up delivery is not sent again by the scheduler.
    before = len(transport.sent)
    assert tasks.retry_due_deliveries() == 0 and len(transport.sent) == before


def test_int10_endpoint_is_disabled_after_repeated_dead_deliveries(
    tenant_a, endpoint, transport
) -> None:
    transport.respond[HOOK] = 410
    for _ in range(services.DISABLE_AFTER_DEAD):
        (i,) = services.queue_event(
            organization_id=tenant_a.org.id, event_type="check.closed", event_id=uuid7(), data={}
        )
        WebhookDelivery.objects.filter(pk=i).update(attempts=services.MAX_ATTEMPTS - 1)
        services.attempt_delivery(i, force=True)
    endpoint.refresh_from_db()
    assert endpoint.is_active is False and "repeated" in endpoint.disabled_reason
    assert (
        services.queue_event(
            organization_id=tenant_a.org.id, event_type="check.closed", event_id=uuid7(), data={}
        )
        == []
    )
    # Re-enabling clears the streak.
    services.update_endpoint(
        endpoint=endpoint, data={"is_active": True}, actor=tenant_a.user("owner")
    )
    endpoint.refresh_from_db()
    assert endpoint.consecutive_failures == 0 and endpoint.disabled_reason == ""


def test_int10_delivery_log_api_test_event_and_redeliver(
    tenant_a, tenant_b, endpoint, transport, client_for
) -> None:
    c = client_for(tenant_a.user("owner"))
    test = c.post(mgmt(tenant_a) + f"/webhook-endpoints/{endpoint.id}/test", {}, format="json")
    assert test.status_code == 200 and test.json()["event_type"] == "ping"
    assert test.json()["status"] == "delivered"
    transport.respond[HOOK] = 503
    (i,) = services.queue_event(
        organization_id=tenant_a.org.id, event_type="check.closed", event_id=uuid7(), data={"x": 1}
    )
    tasks.deliver_webhook(str(i))
    failed = c.get(mgmt(tenant_a) + "/webhook-deliveries", {"status": "failed"}).json()
    assert [d["id"] for d in failed] == [str(i)] and failed[0]["last_status_code"] == 503
    by_endpoint = c.get(
        mgmt(tenant_a) + "/webhook-deliveries", {"endpoint": str(endpoint.id)}
    ).json()
    assert len(by_endpoint) == 2
    detail = c.get(mgmt(tenant_a) + f"/webhook-deliveries/{i}").json()
    assert detail["payload"] == {"x": 1} and detail["attempt_log"][0]["status_code"] == 503
    transport.respond[HOOK] = 200
    again = c.post(mgmt(tenant_a) + f"/webhook-deliveries/{i}/redeliver", {}, format="json")
    assert again.json()["status"] == "delivered" and again.json()["attempts"] == 2
    # Another organization sees none of it.
    other = client_for(tenant_b.user("owner"))
    assert other.get(mgmt(tenant_b) + "/webhook-deliveries").json() == []
    assert other.get(mgmt(tenant_b) + f"/webhook-deliveries/{i}").status_code == 404
    assert (
        other.post(
            mgmt(tenant_b) + f"/webhook-deliveries/{i}/redeliver", {}, format="json"
        ).status_code
        == 404
    )
    assert (
        other.post(
            mgmt(tenant_b) + f"/webhook-endpoints/{endpoint.id}/test", {}, format="json"
        ).status_code
        == 404
    )
    assert (
        other.get(
            mgmt(tenant_b) + "/webhook-deliveries", {"endpoint": str(endpoint.id)}
        ).status_code
        == 404
    )


def test_int10_attempt_log_is_append_only(tenant_a, endpoint) -> None:
    (i,) = services.queue_event(
        organization_id=tenant_a.org.id, event_type="check.closed", event_id=uuid7(), data={}
    )
    services.attempt_delivery(i)
    attempt = WebhookAttempt.objects.get()
    with pytest.raises(PermissionError):
        attempt.save()
    with pytest.raises(PermissionError):
        attempt.delete()


def test_int10_create_endpoint_service_validates(tenant_a) -> None:
    with pytest.raises(errors.ValidationError):
        services.create_endpoint(
            organization=tenant_a.org,
            url="http://x.test",
            event_types=["check.closed"],
            actor=tenant_a.user("owner"),
        )
