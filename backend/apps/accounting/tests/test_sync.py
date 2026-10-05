"""FIN-06 / INT-08 accounting sync: journal, idempotent push, mapping, retry, reconciliation."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from django.utils import timezone
from freezegun import freeze_time

from apps.accounting import journal, selectors, services, tasks
from apps.accounting.models import AccountingConnection, JournalSync, SyncLogEntry, SyncStatus
from apps.core import errors
from apps.core.crypto import decrypt_bytes
from apps.inventory.tests.factories import make_kitchen, stock_up
from apps.orders import services as orders
from apps.payments import services as payments
from apps.payments.tests.factories import open_drawer, ready_check
from apps.reporting import selectors as reporting

from .factories import DAY, LATER, MAPPING, NOW, connect_and_map, sell_day

pytestmark = pytest.mark.django_db
D = date.fromisoformat(DAY)


def lines_by_key(built):  # type: ignore[no-untyped-def]
    return {ln.key: ln for ln in built.lines}


@freeze_time(NOW)
def _sold(tenant, menu, **kw):  # type: ignore[no-untyped-def]
    return sell_day(tenant, menu, **kw)


def test_fin06_journal_balances_and_matches_the_eod_report(tenant_a, menu) -> None:
    closed = _sold(tenant_a, menu)
    with freeze_time(LATER):
        built = journal.build(tenant_a.location, D)
        eod = reporting.end_of_day(tenant_a.location, D)
    assert built.debit_total == built.credit_total > 0
    lines = lines_by_key(built)
    assert lines["sales:Mains"].credit == eod.totals.net
    assert lines["tax"].credit == eod.totals.tax == sum(int(c.tax_total) for c in closed)
    assert lines["tips"].credit == 380
    # Tenders: card and cash each carry their sale plus tip.
    assert lines["tender:card"].debit == int(closed[0].total) + 180
    assert lines["tender:cash"].debit == int(closed[1].total) + 200
    assert "rounding" not in lines  # nothing left over on a clean day
    assert built.summary["rounding"] == 0


def test_fin06_house_account_charges_debit_receivable(tenant_a, menu) -> None:
    acct = payments.save_house_account(
        organization=tenant_a.org,
        data={
            "name": "Acme Corp",
            "credit_limit": 50_000,
            "contact_name": "Ann",
            "email": "a@x.test",
        },
        actor=tenant_a.user("gm"),
    )
    closed = _sold(tenant_a, menu, house_account=acct)
    with freeze_time(LATER):
        built = journal.build(tenant_a.location, D)
    assert lines_by_key(built)["tender:house"].debit == int(closed[2].total)
    assert built.debit_total == built.credit_total


def test_fin06_cogs_and_inventory_come_from_the_stock_ledger(
    tenant_a, django_capture_on_commit_callbacks
) -> None:
    k = make_kitchen(tenant_a)
    stock_up(tenant_a, k.potato, 5000, 1)
    with freeze_time(NOW):
        open_drawer(tenant_a)
        with django_capture_on_commit_callbacks(execute=True):
            check = ready_check(tenant_a, k.menu)
        payments.pay_cash(
            location=tenant_a.location,
            check_id=check.id,
            amount=check.total,
            tendered=check.total,
            actor=tenant_a.user("cashier"),
        )
        orders.close_check(check=check, actor=tenant_a.user("server"))
    with freeze_time(LATER):
        built = journal.build(tenant_a.location, D)
    lines = lines_by_key(built)
    assert lines["cogs"].debit == 250 and lines["inventory"].credit == 250
    assert built.debit_total == built.credit_total


def test_fin06_sync_pushes_once_and_is_idempotent(tenant_a, menu, fake_accounting) -> None:
    _sold(tenant_a, menu)
    connect_and_map(tenant_a)
    with freeze_time(LATER):
        first = services.sync_day(location=tenant_a.location, day=D, actor=tenant_a.user("gm"))
        again = services.sync_day(location=tenant_a.location, day=D, actor=tenant_a.user("gm"))
    assert first.status == SyncStatus.SYNCED and first.external_id == "JE-1"
    assert again.pk == first.pk and fake_accounting.post_calls == 1
    assert JournalSync.objects.count() == 1
    (entry,) = fake_accounting.entries.values()
    assert entry.reference == first.reference and entry.day == D
    assert sum(ln.debit for ln in entry.lines) == sum(ln.credit for ln in entry.lines)
    # Orion keys were translated to the mapped provider accounts.
    assert {ln.account_id for ln in entry.lines} <= set(MAPPING.values())
    assert {ln.account_id for ln in entry.lines if ln.credit} >= {"4000", "2100", "2200"}
    assert SyncLogEntry.objects.filter(sync=first, ok=True, event="push").count() == 1


def test_fin06_category_account_overrides_the_default_sales_account(
    tenant_a, menu, fake_accounting
) -> None:
    _sold(tenant_a, menu)
    connect_and_map(tenant_a)
    services.save_mapping(
        organization=tenant_a.org,
        entries=[{"key": "sales:Mains", "account_id": "4010"}],
        actor=tenant_a.user("owner"),
    )
    with freeze_time(LATER):
        services.sync_day(location=tenant_a.location, day=D)
    (entry,) = fake_accounting.entries.values()
    assert any(ln.account_id == "4010" and ln.credit for ln in entry.lines)


def test_fin06_unmapped_accounts_block_the_push_until_mapped(
    tenant_a, menu, fake_accounting
) -> None:
    _sold(tenant_a, menu)
    connect_and_map(tenant_a)
    services.save_mapping(
        organization=tenant_a.org,
        entries=[{"key": "tax", "account_id": ""}],
        actor=tenant_a.user("owner"),
    )
    with freeze_time(LATER):
        sync = services.sync_day(location=tenant_a.location, day=D, actor=tenant_a.user("gm"))
        assert sync.status == SyncStatus.BLOCKED and "tax" in sync.last_error
        assert fake_accounting.post_calls == 0
        services.save_mapping(
            organization=tenant_a.org,
            entries=[{"key": "tax", "account_id": "2100"}],
            actor=tenant_a.user("owner"),
        )
        done = services.retry_sync(sync=sync, actor=tenant_a.user("gm"))
    assert done.status == SyncStatus.SYNCED and fake_accounting.post_calls == 1


def test_fin06_mapping_rejects_accounts_outside_the_chart(tenant_a) -> None:
    connect_and_map(tenant_a)
    with pytest.raises(errors.ValidationError):
        services.save_mapping(
            organization=tenant_a.org,
            entries=[{"key": "tax", "account_id": "9999"}],
            actor=tenant_a.user("owner"),
        )
    with pytest.raises(errors.ValidationError):
        services.save_mapping(
            organization=tenant_a.org,
            entries=[{"key": "bogus", "account_id": "2100"}],
            actor=tenant_a.user("owner"),
        )


def test_fin06_only_a_finished_day_without_open_checks_can_sync(tenant_a, menu) -> None:
    connect_and_map(tenant_a)
    with freeze_time(NOW):
        with pytest.raises(errors.ValidationError):  # today is not over
            services.sync_day(location=tenant_a.location, day=D)
        ready_check(tenant_a, menu, sent=False)  # left open
    with freeze_time(LATER), pytest.raises(errors.BusinessRuleViolation) as exc:
        services.sync_day(location=tenant_a.location, day=D)
    assert exc.value.code == "open_checks"
    assert not JournalSync.objects.exists()


def test_fin06_sync_needs_a_connection(tenant_a) -> None:
    with freeze_time(LATER), pytest.raises(errors.Conflict) as exc:
        services.sync_day(location=tenant_a.location, day=D)
    assert exc.value.code == "not_connected"


def test_int08_failed_push_retries_with_backoff_under_the_same_reference(
    tenant_a, menu, fake_accounting
) -> None:
    _sold(tenant_a, menu)
    connect_and_map(tenant_a)
    fake_accounting.fail_next(2)
    with freeze_time(LATER) as clock:
        sync = services.sync_day(location=tenant_a.location, day=D)
        assert sync.status == SyncStatus.FAILED and sync.attempts == 1
        assert sync.next_attempt_at == timezone.now() + timedelta(minutes=5)
        assert tasks.sync_closed_days() == 0  # backoff not over: nothing attempted
        assert fake_accounting.post_calls == 1
        clock.tick(timedelta(minutes=6))
        assert tasks.sync_closed_days() == 1  # second failure
        sync.refresh_from_db()
        assert sync.status == SyncStatus.FAILED and sync.attempts == 2
        clock.tick(timedelta(minutes=16))
        assert tasks.sync_closed_days() == 1  # succeeds
    sync.refresh_from_db()
    assert sync.status == SyncStatus.SYNCED and sync.attempts == 3
    assert len(fake_accounting.entries) == 1  # one entry at the provider, whatever the retries
    log = list(selectors.log_for(sync))
    assert [e.ok for e in log] == [False, False, True]


def test_int08_non_retryable_failure_waits_for_a_person(tenant_a, menu, fake_accounting) -> None:
    _sold(tenant_a, menu)
    connect_and_map(tenant_a)
    fake_accounting.fail_next(1, retryable=False)
    with freeze_time(LATER):
        sync = services.sync_day(location=tenant_a.location, day=D)
        assert sync.status == SyncStatus.FAILED and sync.next_attempt_at is None
        assert tasks.sync_closed_days() == 0
        done = services.retry_sync(sync=sync, actor=tenant_a.user("gm"))
    assert done.status == SyncStatus.SYNCED


def test_int08_gives_up_scheduling_after_the_last_attempt(tenant_a, menu, fake_accounting) -> None:
    _sold(tenant_a, menu)
    connect_and_map(tenant_a)
    fake_accounting.fail_next(99)
    with freeze_time(LATER) as clock:
        sync = services.sync_day(location=tenant_a.location, day=D)
        for _ in range(services.MAX_ATTEMPTS - 1):
            clock.tick(timedelta(hours=13))
            sync = services.sync_day(location=tenant_a.location, day=D, force=True)
    assert sync.attempts == services.MAX_ATTEMPTS and sync.next_attempt_at is None


def test_int08_oauth_tokens_are_encrypted_at_rest(tenant_a) -> None:
    connect_and_map(tenant_a)
    conn = AccountingConnection.objects.get(organization=tenant_a.org)
    assert "fake-access" not in conn.access_token_encrypted
    assert "fake-refresh" not in conn.refresh_token_encrypted
    assert decrypt_bytes(conn.access_token_encrypted.encode()).decode() == "fake-access-1"
    assert decrypt_bytes(conn.refresh_token_encrypted.encode()).decode() == "fake-refresh-1"


def test_int08_rejected_token_is_refreshed_once_and_the_push_succeeds(
    tenant_a, menu, fake_accounting
) -> None:
    _sold(tenant_a, menu)
    connect_and_map(tenant_a)
    fake_accounting.access_expired = True
    with freeze_time(LATER):
        sync = services.sync_day(location=tenant_a.location, day=D)
    assert sync.status == SyncStatus.SYNCED and fake_accounting.refresh_calls >= 1
    conn = AccountingConnection.objects.get(organization=tenant_a.org)
    assert decrypt_bytes(conn.access_token_encrypted.encode()).decode().startswith("fake-access-")
    assert not conn.needs_reauth


def test_int08_oauth_state_is_single_use_and_codes_are_checked(tenant_a) -> None:
    owner = tenant_a.user("owner")
    url, state = services.authorize_url(organization=tenant_a.org, provider="xero")
    assert state in url
    with pytest.raises(errors.ValidationError):  # forged state
        services.connect(
            organization=tenant_a.org,
            provider="xero",
            code="fake-code",
            state="x",
            tenant_id="t",
            actor=owner,
        )
    with pytest.raises(errors.ValidationError):  # provider rejects the code
        services.connect(
            organization=tenant_a.org,
            provider="xero",
            code="nope",
            state=state,
            tenant_id="t",
            actor=owner,
        )
    _, state = services.authorize_url(organization=tenant_a.org, provider="xero")
    services.connect(
        organization=tenant_a.org,
        provider="xero",
        code="fake-code",
        state=state,
        tenant_id="t",
        actor=owner,
    )
    with pytest.raises(errors.ValidationError):  # replayed state
        services.connect(
            organization=tenant_a.org,
            provider="xero",
            code="fake-code",
            state=state,
            tenant_id="t",
            actor=owner,
        )


def test_int08_switching_provider_clears_the_account_mapping(tenant_a) -> None:
    connect_and_map(tenant_a, "qbo")
    assert selectors.mappings(tenant_a.org)
    owner = tenant_a.user("owner")
    _, state = services.authorize_url(organization=tenant_a.org, provider="xero")
    services.connect(
        organization=tenant_a.org,
        provider="xero",
        code="fake-code",
        state=state,
        tenant_id="t",
        actor=owner,
    )
    assert not selectors.mappings(tenant_a.org)
    services.disconnect(organization=tenant_a.org, actor=owner)
    assert selectors.connection(tenant_a.org) is None


def test_fin06_scheduled_run_syncs_yesterday_once(tenant_a, menu, fake_accounting) -> None:
    _sold(tenant_a, menu)
    connect_and_map(tenant_a)
    with freeze_time(LATER):
        assert tasks.sync_closed_days() == 1
        assert tasks.sync_closed_days() == 0
    assert fake_accounting.post_calls == 1
    assert JournalSync.objects.get().business_day == D


def test_fin06_reconciliation_flags_a_day_that_changed_after_sync(tenant_a, menu) -> None:
    closed = _sold(tenant_a, menu)
    connect_and_map(tenant_a)
    with freeze_time(LATER):
        services.sync_day(location=tenant_a.location, day=D)
        (row,) = selectors.reconciliation(tenant_a.location, D, D)
        assert row.status == "synced" and row.matched and not any(row.variance.values())
        assert row.orion["net_sales"] == row.synced["net_sales"]
    # A card refund recorded after the day was pushed.
    with freeze_time("2026-10-06 16:00:00"):
        card = _payments(tenant_a, closed[0])[0]
        payments.refund(
            payment=card, amount=100, reason="Late complaint", actor=tenant_a.user("gm")
        )
    with freeze_time("2026-10-06 17:00:00"):
        (row,) = selectors.reconciliation(tenant_a.location, D, D)
        assert row.status == "synced" and not row.matched
        assert row.variance["refunds"] == 100
        # A day that was never pushed reads as not synced.
        rows = selectors.reconciliation(tenant_a.location, D - timedelta(days=1), D)
        assert [r.status for r in rows] == ["not_synced", "synced"]


def _payments(tenant, check):  # type: ignore[no-untyped-def]
    from apps.payments import selectors as pay_selectors

    return list(pay_selectors.payments_for_check(tenant.location, check.id))


def test_fin06_reconciliation_range_is_bounded(tenant_a) -> None:
    with pytest.raises(errors.ValidationError):
        selectors.reconciliation(tenant_a.location, D, D - timedelta(days=1))
    with pytest.raises(errors.ValidationError):
        selectors.reconciliation(tenant_a.location, D - timedelta(days=40), D)


def test_fin06_a_day_without_sales_posts_nothing(tenant_a, fake_accounting) -> None:
    connect_and_map(tenant_a)
    with freeze_time(LATER):
        sync = services.sync_day(location=tenant_a.location, day=D)
    assert sync.status == SyncStatus.SYNCED and sync.external_id == ""
    assert fake_accounting.post_calls == 0
