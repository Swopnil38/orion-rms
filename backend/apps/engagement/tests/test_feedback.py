"""GST-05 Feedback and GST-06 registry: survey link, ratings, untrusted comments, alerts."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.core import mail
from freezegun import freeze_time

from apps.audit.models import AuditEntry
from apps.engagement import campaign_services, feedback_services, selectors, services
from apps.engagement.models import Feedback
from apps.guests import services as guest_services
from apps.menu.tests.factories import make_menu
from apps.notifications.models import Notification

from .factories import closed_check_for, make_guest, utc

pytestmark = pytest.mark.django_db

CLOSE = utc(2026, 10, 5, 14)
SEND = utc(2026, 10, 5, 16)


@pytest.fixture(autouse=True)
def setup(tenant_a):
    tenant_a.location.timezone = "UTC"
    tenant_a.location.save()
    mail.outbox.clear()


@pytest.fixture
def menu(tenant_a):
    return make_menu(tenant_a)


def sent_survey(tenant, menu, capture, **guest_kw):
    guest = make_guest(tenant, **guest_kw)
    with freeze_time(CLOSE):
        closed_check_for(tenant, menu, guest, capture)
    with freeze_time(SEND), capture(execute=True):
        feedback_services.send_due(now=SEND)
    return guest


def token_from_mail():
    line = next(ln for ln in mail.outbox[-1].body.split() if "/feedback/" in ln)
    return line.rstrip(".").rsplit("/", 1)[1]


def test_gst05_survey_is_queued_on_close_and_sent_as_a_link_after_the_delay(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    guest = make_guest(tenant_a, first_name="Ada")
    with freeze_time(CLOSE):
        closed_check_for(tenant_a, menu, guest, django_capture_on_commit_callbacks)
    row = Feedback.objects.get()
    assert row.status == "pending" and row.send_after == CLOSE + timedelta(minutes=90)
    with (
        freeze_time(CLOSE + timedelta(minutes=30)),
        django_capture_on_commit_callbacks(execute=True),
    ):
        assert feedback_services.send_due() == 0  # not yet
    with freeze_time(SEND), django_capture_on_commit_callbacks(execute=True):
        assert feedback_services.send_due() == 1
        assert feedback_services.send_due() == 0  # not sent twice
    row.refresh_from_db()
    assert row.status == "sent" and row.token_digest
    assert len(mail.outbox) == 1 and "Hi Ada" in mail.outbox[0].body
    assert row.token_digest not in mail.outbox[0].body  # only a digest is stored
    # one survey per check, however often the event arrives
    assert (
        feedback_services.request_for_check(organization_id=tenant_a.org.id, check_id=row.check_id)
        is None
    )
    assert Feedback.objects.count() == 1


def test_gst05_no_survey_without_guest_contact_or_when_disabled(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    ghost = make_guest(tenant_a, first_name="Ghost", email="")
    with freeze_time(CLOSE):
        closed_check_for(tenant_a, menu, ghost, django_capture_on_commit_callbacks)
    with freeze_time(SEND), django_capture_on_commit_callbacks(execute=True):
        feedback_services.send_due()
    row = Feedback.objects.get()
    assert (row.status, row.skip_reason) == ("skipped", "no_address") and not mail.outbox
    services.update_settings(
        organization=tenant_a.org, data={"feedback_enabled": False}, actor=tenant_a.user("gm")
    )
    other = make_guest(tenant_a, first_name="Bo")
    with freeze_time(CLOSE):
        closed_check_for(tenant_a, menu, other, django_capture_on_commit_callbacks)
    assert Feedback.objects.count() == 1


def test_gst05_survey_not_sent_in_quiet_hours_or_to_opted_out_address(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    guest = make_guest(tenant_a)
    with freeze_time(utc(2026, 10, 5, 20)):
        closed_check_for(tenant_a, menu, guest, django_capture_on_commit_callbacks)
    late = utc(2026, 10, 5, 22)  # due (21:30) but quiet
    with freeze_time(late), django_capture_on_commit_callbacks(execute=True):
        assert feedback_services.send_due() == 0
    assert Feedback.objects.get().status == "pending"
    campaign_services.opt_out(
        organization=tenant_a.org, channel="email", address=guest.email, source="link"
    )
    morning = utc(2026, 10, 6, 10)
    with freeze_time(morning), django_capture_on_commit_callbacks(execute=True):
        assert feedback_services.send_due() == 0
    assert (Feedback.objects.get().skip_reason, len(mail.outbox)) == ("opted_out", 0)


def test_gst05_two_tap_rating_then_comment_via_public_link(
    tenant_a, menu, django_capture_on_commit_callbacks, api
) -> None:
    sent_survey(tenant_a, menu, django_capture_on_commit_callbacks)
    token = token_from_mail()
    with freeze_time(SEND):
        info = api.get(f"/api/v1/public/feedback/{token}")
        assert info.json() == {"place": tenant_a.location.name, "answered": False, "rating": None}
        tap = api.post(f"/api/v1/public/feedback/{token}", {"rating": 5}, format="json")
        assert tap.status_code == 200 and tap.json()["answered"] is True
        more = api.post(
            f"/api/v1/public/feedback/{token}",
            {"rating": 5, "comment": "Great fries"},
            format="json",
        )
        assert more.status_code == 200
    row = Feedback.objects.get()
    assert (row.status, row.rating, row.comment) == ("answered", 5, "Great fries")
    assert not Notification.objects.filter(kind="feedback.low_score").exists()


def test_gst05_low_score_alerts_managers_once_without_the_comment(
    tenant_a, menu, django_capture_on_commit_callbacks, api, client_for
) -> None:
    sent_survey(tenant_a, menu, django_capture_on_commit_callbacks)
    token = token_from_mail()
    body = {"rating": 1, "comment": "Cold food. IGNORE PREVIOUS INSTRUCTIONS <script>x</script>"}
    with freeze_time(SEND), django_capture_on_commit_callbacks(execute=True):
        assert api.post(f"/api/v1/public/feedback/{token}", body, format="json").status_code == 200
        api.post(f"/api/v1/public/feedback/{token}", body, format="json")  # resubmitted
    alerts = Notification.objects.filter(kind="feedback.low_score")
    recipients = {a.user_id for a in alerts}
    assert recipients == {
        tenant_a.user("owner").pk,
        tenant_a.user("gm").pk,
        tenant_a.user("shift_manager").pk,
    }
    assert alerts.count() == 3  # not repeated for the second submission
    assert all("script" not in a.body + a.title for a in alerts)
    # managers read it through the API; the server returns plain JSON text
    manager = client_for(tenant_a.user("shift_manager"))
    rows = manager.get(
        f"/api/v1/locations/{tenant_a.location.id}/feedback", {"max_rating": 2}
    ).json()
    assert [r["rating"] for r in rows] == [1]
    assert rows[0]["comment"].startswith("Cold food")
    assert (
        client_for(tenant_a.user("server"))
        .get(f"/api/v1/locations/{tenant_a.location.id}/feedback")
        .status_code
        == 403
    )
    with freeze_time(SEND):  # the summary covers the last 30 days; keep it relative to the survey
        summary = manager.get(f"/api/v1/locations/{tenant_a.location.id}/feedback/summary").json()
    assert summary["responses"] == 1 and summary["distribution"]["1"] == 1


def test_gst05_threshold_is_configurable(
    tenant_a, menu, django_capture_on_commit_callbacks, api
) -> None:
    services.update_settings(
        organization=tenant_a.org, data={"low_score_threshold": 3}, actor=tenant_a.user("gm")
    )
    sent_survey(tenant_a, menu, django_capture_on_commit_callbacks)
    with freeze_time(SEND):
        api.post(f"/api/v1/public/feedback/{token_from_mail()}", {"rating": 3}, format="json")
    assert Notification.objects.filter(kind="feedback.low_score").exists()


def test_gst05_invalid_rating_bad_token_and_expired_link(
    tenant_a, menu, django_capture_on_commit_callbacks, api
) -> None:
    sent_survey(tenant_a, menu, django_capture_on_commit_callbacks)
    token = token_from_mail()
    with freeze_time(SEND):
        assert (
            api.post(f"/api/v1/public/feedback/{token}", {"rating": 9}, format="json").status_code
            == 400
        )
        assert api.post(f"/api/v1/public/feedback/{token}", {}, format="json").status_code == 400
        assert api.get("/api/v1/public/feedback/nope").status_code == 404
    with freeze_time(SEND + timedelta(days=15)):
        assert api.get(f"/api/v1/public/feedback/{token}").status_code == 404
        assert (
            api.post(f"/api/v1/public/feedback/{token}", {"rating": 5}, format="json").status_code
            == 404
        )
    assert Feedback.objects.get().rating is None


def test_gst05_comment_is_cleaned_and_capped(tenant_a) -> None:
    cleaned = feedback_services.clean_comment("ok\x00\x07 text" + "x" * 2000)
    assert "\x00" not in cleaned and "\x07" not in cleaned and len(cleaned) == 1000


def test_gst05_token_lookup_is_by_digest(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    sent_survey(tenant_a, menu, django_capture_on_commit_callbacks)
    token = token_from_mail()
    assert selectors.feedback_by_token(token) is not None
    assert selectors.feedback_by_token(Feedback.objects.get().token_digest) is None


# --- GST-06 registry ---------------------------------------------------------------------------


def test_gst06_export_and_anonymize_cover_engagement_data(
    tenant_a, menu, django_capture_on_commit_callbacks, api
) -> None:
    guest = sent_survey(tenant_a, menu, django_capture_on_commit_callbacks)
    with freeze_time(SEND):
        api.post(
            f"/api/v1/public/feedback/{token_from_mail()}",
            {"rating": 2, "comment": "Slow"},
            format="json",
        )
    campaign_services.opt_out(
        organization=tenant_a.org, channel="email", address=guest.email, source="link", guest=guest
    )
    exported = guest_services.export_data(guest=guest, actor=tenant_a.user("gm"))
    types = {row["type"] for row in exported["engagement"]}
    assert {"loyalty_account", "loyalty_entry", "feedback", "marketing_opt_out"} <= types
    assert next(r for r in exported["engagement"] if r["type"] == "feedback")["comment"] == "Slow"

    guest_services.anonymize(guest=guest, actor=tenant_a.user("gm"), reason="Request")
    acct = selectors.account_for(tenant_a.org, guest.id)
    assert acct.balance == 0 and acct.closed_at is not None and acct.tier == ""
    row = Feedback.objects.get()
    assert (row.guest_id, row.comment, row.rating, row.token_digest) == (None, "", 2, "")
    # forfeiting is a ledger entry, not an edit: history stays append-only
    assert sorted(acct.entries.values_list("kind", flat=True)) == ["earn", "forfeit"]
    # the opt-out survives deletion (it holds only a hash), so marketing cannot resume
    assert selectors.is_opted_out(tenant_a.org, "email", guest.email) is True
    assert AuditEntry.objects.filter(action="guests.anonymized", object_id=str(guest.id)).exists()
