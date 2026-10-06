"""GST-04 Campaigns: segments, consent, quiet hours, opt-outs, send logs."""

from __future__ import annotations

import pytest
from django.core import mail
from freezegun import freeze_time

from apps.core import errors
from apps.engagement import campaign_services as cs
from apps.engagement import selectors, services
from apps.engagement.models import Campaign, CampaignRecipient, OptOut
from apps.integrations import registry
from apps.notifications import services as notifications

from .factories import make_guest, utc, visit

pytestmark = pytest.mark.django_db

NOW = utc(2026, 10, 5, 14)  # 2pm: outside quiet hours for a UTC location


@pytest.fixture(autouse=True)
def utc_location(tenant_a):
    tenant_a.location.timezone = "UTC"
    tenant_a.location.save()
    registry.fake_sms().outbox.clear()
    mail.outbox.clear()


def regular(tenant, name, *, last=(2026, 8, 1), visits=3, **kw):
    g = make_guest(tenant, first_name=name, **kw)
    for i in range(visits):
        visit(g, tenant, utc(*last, 12 + i), spend=3000, key=f"{name}-{i}")
    return g


def draft(tenant, rules, *, channel="email", **kw):
    segment = cs.save_segment(organization=tenant.org, name="Lapsed", rules=rules)
    return cs.create_campaign(
        location=tenant.location,
        name="Come back",
        segment_id=segment.id,
        channel=channel,
        subject="We miss you, {first_name}" if channel == "email" else "",
        body="Hi {first_name}, table's waiting.",
        actor=tenant.user("gm"),
        **kw,
    )


def run(campaign, capture, now=NOW):
    with freeze_time(now), capture(execute=True):
        cs.send_campaign(campaign=campaign, actor=campaign.created_by)
    campaign.refresh_from_db()
    return campaign


# --- Segments -----------------------------------------------------------------------------------


def test_gst04_segment_builder_visited_3_plus_not_in_45_days(tenant_a) -> None:
    lapsed = regular(tenant_a, "Lapsed", last=(2026, 8, 1))
    regular(tenant_a, "Recent", last=(2026, 10, 1))
    regular(tenant_a, "Few", last=(2026, 8, 1), visits=2)
    rules = {"min_visits": 3, "not_visited_days": 45}
    names = [g.first_name for g in selectors.segment_guests(tenant_a.org, rules, NOW)]
    assert names == [lapsed.first_name]


def test_gst04_segment_rules_spend_tags_tier_and_unknown_keys(tenant_a) -> None:
    big = regular(tenant_a, "Big", tags=["vip"])
    regular(tenant_a, "Small")
    services.adjust_points(
        organization=tenant_a.org,
        guest_id=big.id,
        points=600,
        reason="x",
        actor=tenant_a.user("gm"),
    )
    got = lambda rules: sorted(  # noqa: E731
        g.first_name for g in selectors.segment_guests(tenant_a.org, rules, NOW)
    )
    assert got({"tags_any": ["vip"]}) == ["Big"]
    assert got({"tier": "Silver"}) == ["Big"]
    assert got({"min_lifetime_spend": 9000}) == ["Big", "Small"]
    assert got({"min_lifetime_spend": 9001}) == []
    with pytest.raises(errors.ValidationError):
        cs.save_segment(organization=tenant_a.org, name="x", rules={"min_visit": 3})


def test_gst04_audience_excludes_guests_without_marketing_consent(tenant_a) -> None:
    regular(tenant_a, "Yes")
    regular(tenant_a, "No", marketing_consent=False)
    got = [g.first_name for g in selectors.segment_guests(tenant_a.org, {}, NOW)]
    assert got == ["Yes"]
    assert cs.preview_audience(organization=tenant_a.org, rules={}, now=NOW)["matched"] == 1


# --- Sending ------------------------------------------------------------------------------------


def test_gst04_email_campaign_sends_with_unsubscribe_link_and_logs(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    regular(tenant_a, "Ada")
    regular(tenant_a, "Bo", email="")  # no address: skipped, logged
    campaign = run(draft(tenant_a, {}), django_capture_on_commit_callbacks)
    assert campaign.status == "sent" and (campaign.sent_count, campaign.skipped_count) == (1, 1)
    assert len(mail.outbox) == 1
    msg = mail.outbox[0]
    assert msg.to == ["ada@example.com"] and msg.subject == "We miss you, Ada"
    assert "Hi Ada, table's waiting." in msg.body and "/unsubscribe/" in msg.body
    log = {r.reason or "queued": r.status for r in CampaignRecipient.objects.all()}
    assert log == {"queued": "queued", "no_address": "skipped"}


def test_gst04_sms_campaign_appends_stop_instruction(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    regular(tenant_a, "Ada", phone="555 010 2030")
    run(draft(tenant_a, {}, channel="sms"), django_capture_on_commit_callbacks)
    (sent,) = registry.fake_sms().outbox
    assert sent.to == "+15550102030" and sent.body.endswith("Reply STOP to opt out.")


def test_gst04_quiet_hours_defer_until_morning_then_send(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    regular(tenant_a, "Ada")
    campaign = run(
        draft(tenant_a, {}), django_capture_on_commit_callbacks, now=utc(2026, 10, 5, 23)
    )
    assert campaign.status == "scheduled" and not mail.outbox
    with freeze_time(utc(2026, 10, 6, 8)), django_capture_on_commit_callbacks(execute=True):
        assert cs.process_due() == 0  # 08:00 is still quiet (09:00 end)
    assert not mail.outbox
    with freeze_time(utc(2026, 10, 6, 9)), django_capture_on_commit_callbacks(execute=True):
        assert cs.process_due() == 1
    campaign.refresh_from_db()
    assert campaign.status == "sent" and len(mail.outbox) == 1


def test_gst04_quiet_hours_use_the_organization_setting_and_location_timezone(tenant_a) -> None:
    tenant_a.location.timezone = "America/New_York"
    tenant_a.location.save()
    assert cs.in_quiet_hours(location=tenant_a.location, now=utc(2026, 10, 5, 2))  # 22:00 local
    assert not cs.in_quiet_hours(location=tenant_a.location, now=utc(2026, 10, 5, 16))  # noon
    services.update_settings(
        organization=tenant_a.org,
        data={"quiet_hours_start": 12, "quiet_hours_end": 14},
        actor=tenant_a.user("gm"),
    )
    assert cs.in_quiet_hours(location=tenant_a.location, now=utc(2026, 10, 5, 17))  # 13:00 local


def test_gst04_resending_is_idempotent_one_message_per_guest(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    regular(tenant_a, "Ada")
    campaign = run(draft(tenant_a, {}), django_capture_on_commit_callbacks)
    # a duplicate task run (or a forced re-process) does nothing
    with django_capture_on_commit_callbacks(execute=True):
        assert cs.process_campaign(campaign_id=campaign.id, now=NOW) is False
    Campaign.objects.filter(pk=campaign.pk).update(status="scheduled")
    with django_capture_on_commit_callbacks(execute=True):
        cs.process_campaign(campaign_id=campaign.id, now=NOW)
    assert len(mail.outbox) == 1 and CampaignRecipient.objects.count() == 1


def test_gst04_only_drafts_can_be_sent_or_edited(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    regular(tenant_a, "Ada")
    campaign = run(draft(tenant_a, {}), django_capture_on_commit_callbacks)
    with pytest.raises(errors.InvalidTransition):
        cs.send_campaign(campaign=campaign, actor=tenant_a.user("gm"))
    with pytest.raises(errors.InvalidTransition):
        cs.update_campaign(campaign=campaign, data={"body": "changed"})
    with pytest.raises(errors.InvalidTransition):
        cs.cancel_campaign(campaign=campaign, actor=tenant_a.user("gm"))


def test_gst04_content_validation(tenant_a) -> None:
    segment = cs.save_segment(organization=tenant_a.org, name="All", rules={})
    kw = {
        "location": tenant_a.location,
        "segment_id": segment.id,
        "actor": tenant_a.user("gm"),
        "name": "x",
    }
    with pytest.raises(errors.ValidationError):
        cs.create_campaign(channel="email", subject="", body="hi", **kw)
    with pytest.raises(errors.ValidationError):
        cs.create_campaign(channel="sms", body="x" * 400, **kw)


# --- Unsubscribe and STOP ----------------------------------------------------------------------


def test_gst04_unsubscribe_link_opts_out_and_later_sends_skip(
    tenant_a, django_capture_on_commit_callbacks, api
) -> None:
    regular(tenant_a, "Ada")
    run(draft(tenant_a, {}), django_capture_on_commit_callbacks)
    link = next(ln for ln in mail.outbox[0].body.splitlines() if "/unsubscribe/" in ln)
    token = link.rsplit("/", 1)[1]
    info = api.get(f"/api/v1/public/unsubscribe/{token}")
    assert info.status_code == 200 and info.json() == {"channel": "email"}
    assert not OptOut.objects.exists()  # a GET (mail scanner prefetch) changes nothing
    done = api.post(f"/api/v1/public/unsubscribe/{token}")
    assert done.status_code == 200
    assert api.post(f"/api/v1/public/unsubscribe/{token}").status_code == 200  # replay ok
    assert OptOut.objects.count() == 1
    assert "ada@example.com" not in str(OptOut.objects.values())  # only a hash is kept
    mail.outbox.clear()
    second = run(draft(tenant_a, {}), django_capture_on_commit_callbacks)
    assert not mail.outbox and second.skipped_count == 1
    assert CampaignRecipient.objects.filter(campaign=second).get().reason == "opted_out"
    assert api.post("/api/v1/public/unsubscribe/not-a-token").status_code == 404


def test_gst04_sms_stop_and_start_keywords(tenant_a, django_capture_on_commit_callbacks) -> None:
    regular(tenant_a, "Ada", phone="+15550102030")
    assert notifications.handle_inbound_sms(from_number="+1 555 010 2030", body=" stop ") is True
    assert selectors.is_opted_out(tenant_a.org, "sms", "+15550102030")
    run(draft(tenant_a, {}, channel="sms"), django_capture_on_commit_callbacks)
    assert not registry.fake_sms().outbox
    assert notifications.handle_inbound_sms(from_number="+15550102030", body="START") is True
    assert not selectors.is_opted_out(tenant_a.org, "sms", "+15550102030")
    assert cs.handle_sms_keyword("+15550102030", "hello") is False


def test_gst04_stop_applies_only_to_organizations_that_have_that_guest(tenant_a, tenant_b) -> None:
    regular(tenant_a, "Ada", phone="+15550102030")
    cs.handle_sms_keyword("+15550102030", "STOP")
    assert not selectors.is_opted_out(tenant_b.org, "sms", "+15550102030")


def test_gst04_withdrawn_consent_is_honoured_at_send_time(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    from apps.guests import services as guest_services

    ada = regular(tenant_a, "Ada")
    campaign = draft(tenant_a, {})
    with freeze_time(NOW), django_capture_on_commit_callbacks(execute=True):
        cs.send_campaign(campaign=campaign, actor=tenant_a.user("gm"), at=utc(2026, 10, 5, 15))
        guest_services.update_guest(guest=ada, data={"marketing_consent": False})
    with freeze_time(utc(2026, 10, 5, 16)), django_capture_on_commit_callbacks(execute=True):
        cs.process_due()
    assert not mail.outbox


# --- API ----------------------------------------------------------------------------------------


@freeze_time(NOW)  # sessions must be created inside the frozen clock too
def test_gst04_api_flow_permissions_and_send_log(
    tenant_a, tenant_b, client_for, django_capture_on_commit_callbacks
) -> None:
    regular(tenant_a, "Ada")
    base = f"/api/v1/locations/{tenant_a.location.id}"
    gm = client_for(tenant_a.user("gm"))
    seg = gm.post(f"{base}/segments", {"name": "Lapsed", "rules": {"min_visits": 3}}, format="json")
    assert seg.status_code == 201, seg.content
    preview = gm.post(f"{base}/segments/preview", {"rules": {"min_visits": 3}}, format="json")
    assert preview.json() == {"matched": 1, "email": 1, "sms": 0}
    assert (
        gm.post(f"{base}/segments", {"name": "x", "rules": {"bogus": 1}}, format="json").status_code
        == 400
    )
    created = gm.post(
        f"{base}/campaigns",
        {
            "name": "Hello",
            "segment_id": seg.json()["id"],
            "channel": "email",
            "subject": "Hi",
            "body": "Yo",
        },
        format="json",
    )
    assert created.status_code == 201, created.content
    cid = created.json()["id"]
    shift = client_for(tenant_a.user("shift_manager"))
    assert shift.get(f"{base}/campaigns").status_code == 403
    assert (
        shift.post(
            f"{base}/campaigns/{cid}/send", {}, format="json", HTTP_IDEMPOTENCY_KEY="s"
        ).status_code
        == 403
    )
    with freeze_time(NOW), django_capture_on_commit_callbacks(execute=True):
        sent = gm.post(f"{base}/campaigns/{cid}/send", {}, format="json", HTTP_IDEMPOTENCY_KEY="s1")
    assert sent.status_code == 200 and sent.json()["status"] == "scheduled"  # delivery is async
    assert gm.get(f"{base}/campaigns/{cid}").json()["status"] == "sent"
    log = gm.get(f"{base}/campaigns/{cid}/recipients").json()
    assert [(r["guest_name"], r["status"]) for r in log] == [("Ada", "queued")]
    other = client_for(tenant_b.user("owner"))
    assert other.get(f"/api/v1/locations/{tenant_b.location.id}/campaigns/{cid}").status_code == 404
    assert other.get(f"/api/v1/locations/{tenant_b.location.id}/campaigns").json() == []
