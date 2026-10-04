import pytest
from django.core import mail

from apps.integrations import registry
from apps.notifications import services
from apps.notifications.models import MessageStatus, OutboundMessage

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clear_sms():
    registry.fake_sms().outbox.clear()


def test_plt06_in_app_notifications_are_per_user(tenant_a, tenant_b, client_for) -> None:
    gm = tenant_a.user("gm")
    services.notify(organization_id=tenant_a.org.id, user_id=gm.pk, kind="test", title="Hello")
    services.notify(
        organization_id=tenant_b.org.id,
        user_id=tenant_b.user("gm").pk,
        kind="test",
        title="Other org",
    )
    body = client_for(gm).get("/api/v1/notifications").json()
    assert body["unread"] == 1
    assert [n["title"] for n in body["results"]] == ["Hello"]
    # Another user cannot mark it read.
    other = client_for(tenant_b.user("gm"))
    assert other.post(
        "/api/v1/notifications/read", {"ids": [body["results"][0]["id"]]}, format="json"
    ).json() == {"updated": 0}
    assert client_for(gm).post("/api/v1/notifications/read", {}, format="json").json() == {
        "updated": 1
    }
    assert client_for(gm).get("/api/v1/notifications?unread=1").json()["results"] == []


def test_notifications_require_login(api) -> None:
    assert api.get("/api/v1/notifications").status_code == 401


def test_plt06_email_sent_once_per_dedupe_key(tenant_a, django_capture_on_commit_callbacks) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        first = services.send_email(
            organization_id=tenant_a.org.id,
            to="a@example.com",
            subject="Hi",
            body="Body",
            kind="t",
            dedupe_key="k1",
        )
        again = services.send_email(
            organization_id=tenant_a.org.id,
            to="a@example.com",
            subject="Hi",
            body="Body",
            kind="t",
            dedupe_key="k1",
        )
    assert first is not None and again is None
    assert len(mail.outbox) == 1
    first.refresh_from_db()
    assert first.status == MessageStatus.SENT
    # Delivering again is a no-op.
    services.deliver(first.id)
    assert len(mail.outbox) == 1


def test_plt06_sms_via_fake_adapter(tenant_a, django_capture_on_commit_callbacks) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        services.send_sms(
            organization_id=tenant_a.org.id, to="+15550001111", body="Table ready", kind="t"
        )
    assert [m.body for m in registry.fake_sms().outbox] == ["Table ready"]


def test_failed_delivery_is_recorded_and_retried(tenant_a, monkeypatch) -> None:
    calls = {"n": 0}

    def boom(**kwargs):
        calls["n"] += 1
        raise RuntimeError("provider down")

    monkeypatch.setattr(registry.fake_sms(), "send", boom)
    message = OutboundMessage.objects.create(
        organization=tenant_a.org, channel="sms", to="+1555", body="x", kind="t"
    )
    with pytest.raises(RuntimeError):
        services.deliver(message.id)
    message.refresh_from_db()
    assert message.status == MessageStatus.QUEUED and message.attempts == 1
    assert message.error == "RuntimeError"


def test_inbound_sms_requires_signature(api) -> None:
    seen = []
    services.register_inbound_sms_handler(lambda frm, body: seen.append((frm, body)) or True)
    r = api.post("/api/v1/webhooks/sms", {"From": "+1555", "Body": "C"})
    assert r.status_code == 403
    r = api.post(
        "/api/v1/webhooks/sms",
        {"From": "+1555", "Body": "C"},
        HTTP_X_TWILIO_SIGNATURE="fake-webhook-secret",
    )
    assert r.status_code == 200
    assert seen[-1] == ("+1555", "C")
