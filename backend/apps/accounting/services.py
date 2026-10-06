"""Accounting sync (FIN-06 / INT-08): connect, map accounts, push the daily journal entry."""

from __future__ import annotations

import logging
import secrets
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.core import errors
from apps.core.crypto import decrypt_bytes, encrypt_bytes
from apps.core.time import business_day
from apps.integrations import registry
from apps.integrations.accounting import (
    PROVIDERS,
    AccountingError,
    AccountingProvider,
    AuthExpired,
    ExternalAccount,
    JournalEntry,
    JournalLine,
    OAuthTokens,
)
from apps.tenancy import selectors as tenancy

from . import journal, selectors
from .models import (
    AccountingConnection,
    AccountMapping,
    JournalSync,
    SyncLogEntry,
    SyncStatus,
)

logger = logging.getLogger(__name__)

# Minutes to wait after the nth failed push; after that a person has to press retry.
BACKOFF_MINUTES = (5, 15, 60, 240, 720)
MAX_ATTEMPTS = len(BACKOFF_MINUTES) + 1
REFRESH_MARGIN = timedelta(seconds=60)


class NotConnected(errors.Conflict):
    code = "not_connected"
    default_message = "Connect QuickBooks Online or Xero first."


class ReauthRequired(errors.Conflict):
    code = "reauth_required"
    default_message = "The accounting connection has expired. Connect it again."


# --- Connection ----------------------------------------------------------------------------------


def _enc(value: str) -> str:
    return encrypt_bytes(value.encode()).decode()


def _dec(value: str) -> str:
    return decrypt_bytes(value.encode()).decode()


def _store_tokens(conn: AccountingConnection, tokens: OAuthTokens) -> None:
    conn.access_token_encrypted = _enc(tokens.access_token)
    conn.refresh_token_encrypted = _enc(tokens.refresh_token)
    conn.token_expires_at = tokens.expires_at
    conn.tenant_id = tokens.tenant_id
    conn.needs_reauth = False


def authorize_url(*, organization: Any, provider: str) -> tuple[str, str]:
    """(URL to send the owner to, state). The state is single-use and expires in ten minutes."""
    if provider not in PROVIDERS:
        raise errors.ValidationError(fields={"provider": ["Unknown provider."]})
    state = secrets.token_urlsafe(24)
    cache.set(f"acct-oauth:{organization.id}:{state}", provider, timeout=600)
    return registry.accounting(provider).authorize_url(state=state), state


def connect(
    *, organization: Any, provider: str, code: str, state: str, tenant_id: str, actor: Any
) -> AccountingConnection:
    """Finish OAuth: trade the code for tokens and keep them encrypted. Connecting a different
    provider replaces the old connection and its account mapping (account ids differ)."""
    if provider not in PROVIDERS:
        raise errors.ValidationError(fields={"provider": ["Unknown provider."]})
    state_key = f"acct-oauth:{organization.id}:{state}"
    if cache.get(state_key) != provider:
        raise errors.ValidationError(
            "The sign-in expired. Start again.",
            code="invalid_state",
            fields={"state": ["Invalid."]},
        )
    cache.delete(state_key)
    try:
        tokens = registry.accounting(provider).exchange_code(code=code, tenant_id=tenant_id)
    except AccountingError as exc:
        raise errors.ValidationError(str(exc), code="authorization_failed") from None
    with transaction.atomic():
        conn = (
            AccountingConnection.objects.select_for_update()
            .filter(organization=organization)
            .first()
        )
        if conn is not None and conn.provider != provider:
            AccountMapping.objects.filter(organization=organization).delete()
        if conn is None:
            conn = AccountingConnection(organization=organization, created_by=actor)
        conn.provider = provider
        _store_tokens(conn, tokens)
        conn.save()
        audit.record(
            organization_id=organization.id,
            action="accounting.connected",
            object_type="accounting_connection",
            object_id=str(conn.id),
            actor_id=actor.id,
            after={"provider": provider},
        )
    return conn


def disconnect(*, organization: Any, actor: Any) -> None:
    with transaction.atomic():
        conn = selectors.connection(organization)
        if conn is None:
            return
        audit.record(
            organization_id=organization.id,
            action="accounting.disconnected",
            object_type="accounting_connection",
            object_id=str(conn.id),
            actor_id=actor.id,
            before={"provider": conn.provider},
        )
        conn.delete()  # tokens are destroyed with the row


def _refresh(conn: AccountingConnection, adapter: AccountingProvider) -> OAuthTokens:
    old = OAuthTokens(
        _dec(conn.access_token_encrypted),
        _dec(conn.refresh_token_encrypted),
        conn.token_expires_at,
        conn.tenant_id,
    )
    try:
        fresh = adapter.refresh(old)
    except AccountingError as exc:
        if not exc.retryable:  # the refresh token is dead: a person must reconnect
            conn.needs_reauth = True
            conn.save(update_fields=["needs_reauth", "updated_at"])
        raise
    _store_tokens(conn, fresh)
    conn.save()
    return fresh


def _call[T](conn: AccountingConnection, fn: Callable[[AccountingProvider, OAuthTokens], T]) -> T:
    """Run a provider call with fresh tokens, refreshing once if the token is rejected."""
    adapter = registry.accounting(conn.provider)
    if conn.token_expires_at - timezone.now() <= REFRESH_MARGIN:
        tokens = _refresh(conn, adapter)
    else:
        tokens = OAuthTokens(
            _dec(conn.access_token_encrypted),
            _dec(conn.refresh_token_encrypted),
            conn.token_expires_at,
            conn.tenant_id,
        )
    try:
        return fn(adapter, tokens)
    except AuthExpired:
        return fn(adapter, _refresh(conn, adapter))


def _require_connection(org: Any) -> AccountingConnection:
    conn = selectors.connection(org)
    if conn is None:
        raise NotConnected()
    if conn.needs_reauth:
        raise ReauthRequired()
    return conn


def chart_of_accounts(*, organization: Any) -> list[ExternalAccount]:
    conn = _require_connection(organization)
    try:
        return _call(conn, lambda adapter, tokens: adapter.accounts(tokens))
    except AccountingError as exc:
        raise errors.DomainError(str(exc), code="provider_unavailable") from None


# --- Account mapping -----------------------------------------------------------------------------


def save_mapping(*, organization: Any, entries: list[dict[str, str]], actor: Any) -> None:
    """Set (or, with an empty ``account_id``, clear) the account for each ledger key. Accounts
    are checked against the connected chart of accounts."""
    chart = {a.id: a for a in chart_of_accounts(organization=organization)}
    problems: dict[str, list[str]] = {}
    for i, entry in enumerate(entries):
        if not journal.is_valid_key(entry["key"]):
            problems[f"entries[{i}].key"] = ["Unknown ledger key."]
        elif entry["account_id"] and entry["account_id"] not in chart:
            problems[f"entries[{i}].account_id"] = ["This account is not in the connected chart."]
    if problems:
        raise errors.ValidationError(fields=problems)
    with transaction.atomic():
        existing = selectors.mappings(organization)
        for entry in entries:
            key, account_id = entry["key"], entry["account_id"]
            if not account_id:
                AccountMapping.objects.filter(organization=organization, key=key).delete()
                continue
            AccountMapping.objects.update_or_create(
                organization=organization,
                key=key,
                defaults={"account_id": account_id, "account_name": chart[account_id].name},
            )
        audit.record(
            organization_id=organization.id,
            action="accounting.mapping_changed",
            object_type="accounting_mapping",
            object_id=str(organization.id),
            actor_id=actor.id,
            before={k: m.account_id for k, m in existing.items()},
            after={e["key"]: e["account_id"] for e in entries},
        )


# --- Daily journal -------------------------------------------------------------------------------


def _check_day_closed(location: Any, day: date, built: journal.DayJournal) -> None:
    if day >= business_day(location, timezone.now()):
        raise errors.ValidationError(
            "That business day is not over yet.", fields={"business_day": ["Pick a closed day."]}
        )
    if built.summary["open_checks"]:
        raise errors.BusinessRuleViolation(
            f"{built.summary['open_checks']} check(s) are still open for this day. "
            "Close or void them first.",
            code="open_checks",
        )


check_day_closed = _check_day_closed  # shared with the in-house ledger (ledger_services)


def preview(*, location: Any, day: date) -> tuple[journal.DayJournal, list[str]]:
    """The journal as it would be posted, and the ledger keys that still have no account."""
    built = journal.build(location, day)
    return built, selectors.unmapped_keys(built.lines, selectors.mappings(location.organization))


def _log(sync: JournalSync, event: str, ok: bool, message: str = "") -> None:
    SyncLogEntry.objects.create(
        organization_id=sync.organization_id,
        location=sync.location,
        sync=sync,
        event=event,
        ok=ok,
        message=message[:300],
        attempt=sync.attempts,
    )


def reference_for(location: Any, day: date) -> str:
    return f"orion-je-{location.id.hex}-{day:%Y%m%d}"


def sync_day(
    *, location: Any, day: date, actor: Any | None = None, force: bool = False
) -> JournalSync:
    """Build the closed day's journal and push it, once. Replaying is safe: a synced day is
    returned untouched, and the provider is given the same reference on every retry so it cannot
    book the entry twice. ``force`` ignores the retry backoff (a person pressed the button)."""
    org = location.organization
    conn = _require_connection(org)
    built = journal.build(location, day)
    _check_day_closed(location, day, built)
    mapped = selectors.mappings(org)
    with transaction.atomic():
        sync, _ = JournalSync.objects.select_for_update().get_or_create(
            location=location,
            business_day=day,
            defaults={
                "organization": org,
                "provider": conn.provider,
                "reference": reference_for(location, day),
            },
        )
        if sync.status == SyncStatus.SYNCED:
            return sync
        now = timezone.now()
        if not force and sync.next_attempt_at and sync.next_attempt_at > now:
            return sync
        sync.provider = conn.provider
        sync.lines = [
            {"key": ln.key, "description": ln.description, "debit": ln.debit, "credit": ln.credit}
            for ln in built.lines
        ]
        sync.summary = built.summary
        sync.debit_total = built.debit_total
        sync.credit_total = built.credit_total
        if not built.lines:  # a day with no sales: nothing to book
            sync.status = SyncStatus.SYNCED
            sync.synced_at = now
            sync.last_error = ""
            sync.next_attempt_at = None
            sync.save()
            _log(sync, "push", True, "Nothing to post for this day.")
            return sync
        missing = selectors.unmapped_keys(built.lines, mapped)
        if missing:
            sync.status = SyncStatus.BLOCKED
            sync.last_error = f"Map these accounts first: {', '.join(missing)}"[:300]
            sync.next_attempt_at = None
            sync.save()
            _log(sync, "blocked", False, sync.last_error)
            return sync
        entry = JournalEntry(
            reference=sync.reference,
            day=day,
            memo=f"ORION daily sales, {location.name}, {day.isoformat()}",
            currency=location.currency,
            lines=[
                JournalLine(
                    account_id=selectors.resolve_account(ln.key, mapped).account_id,  # type: ignore[union-attr]
                    description=ln.description,
                    debit=ln.debit,
                    credit=ln.credit,
                )
                for ln in built.lines
            ],
        )
        sync.attempts += 1
        try:
            sync.external_id = _call(
                conn, lambda adapter, tokens: adapter.post_journal_entry(tokens, entry)
            )
        except AccountingError as exc:
            sync.status = SyncStatus.FAILED
            sync.last_error = str(exc)[:300]
            retry = exc.retryable and sync.attempts < MAX_ATTEMPTS
            sync.next_attempt_at = (
                now + timedelta(minutes=BACKOFF_MINUTES[sync.attempts - 1]) if retry else None
            )
            sync.save()
            _log(sync, "push", False, sync.last_error)
            return sync
        sync.status = SyncStatus.SYNCED
        sync.synced_at = timezone.now()
        sync.last_error = ""
        sync.next_attempt_at = None
        sync.save()
        _log(sync, "push", True, f"Posted as {sync.external_id}")
        audit.record(
            organization_id=org.id,
            location_id=location.id,
            action="accounting.synced",
            object_type="journal_sync",
            object_id=str(sync.id),
            actor_id=getattr(actor, "id", None),
            after={"business_day": day.isoformat(), "external_id": sync.external_id},
        )
        return sync


def retry_sync(*, sync: JournalSync, actor: Any) -> JournalSync:
    if sync.status == SyncStatus.SYNCED:
        raise errors.InvalidTransition("This day is already synced.")
    return sync_day(location=sync.location, day=sync.business_day, actor=actor, force=True)


def run_scheduled(*, now: Any = None) -> int:
    """Beat: push yesterday's journal for every connected organization that has not been pushed,
    and retry failed pushes whose backoff has passed. Returns how many pushes were attempted."""
    now = now or timezone.now()
    attempted = 0
    for org_id in selectors.connected_org_ids():
        for location in tenancy.locations_for_scopes(org_ids=[org_id], location_ids=[]):
            day = business_day(location, now) - timedelta(days=1)
            if selectors.syncs(location).filter(business_day=day).exists():
                continue
            try:
                sync_day(location=location, day=day)
                attempted += 1
            except errors.DomainError:
                logger.info("accounting sync skipped", extra={"location_id": str(location.id)})
    for sync in selectors.due_retries(now).select_related("location__organization"):
        try:
            sync_day(location=sync.location, day=sync.business_day, force=True)
            attempted += 1
        except errors.DomainError:
            logger.info("accounting retry skipped", extra={"sync_id": str(sync.id)})
    return attempted
