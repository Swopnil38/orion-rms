"""Live QuickBooks Online and Xero adapters (INT-08). Only built when ``INTEGRATIONS_MODE=live``;
tests never reach them (they use :mod:`.fake`)."""

from __future__ import annotations

import base64
import json
import re
from datetime import timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

import httpx
from django.conf import settings
from django.utils import timezone

from .base import (
    AccountingError,
    AuthExpired,
    ExternalAccount,
    JournalEntry,
    OAuthTokens,
)

TIMEOUT = 20.0


def _decimal(minor: int) -> Decimal:
    return (Decimal(minor) / 100).quantize(Decimal("0.01"))


def _dump(payload: dict[str, Any]) -> bytes:
    """JSON with Decimal amounts written as exact numbers (never through a float)."""
    text = json.dumps(payload, default=lambda o: f"@@{o}@@")
    return re.sub(r'"@@(-?[\d.]+)@@"', r"\1", text).encode()


def _raise_for(response: httpx.Response) -> None:
    if response.status_code == 401:
        raise AuthExpired()
    if response.status_code >= 500 or response.status_code == 429:
        raise AccountingError(f"Provider error {response.status_code}.", retryable=True)
    if response.status_code >= 400:
        raise AccountingError(
            f"The provider rejected the request ({response.status_code}).", retryable=False
        )


def _token_call(
    url: str, client_id: str, secret: str, data: dict[str, str], tenant_id: str
) -> OAuthTokens:
    basic = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    try:
        r = httpx.post(url, data=data, headers={"Authorization": f"Basic {basic}"}, timeout=TIMEOUT)
    except httpx.HTTPError as exc:
        raise AccountingError("Could not reach the accounting provider.") from exc
    if r.status_code in (400, 401):
        raise AccountingError("The authorization was rejected.", retryable=False)
    _raise_for(r)
    body = r.json()
    return OAuthTokens(
        access_token=body["access_token"],
        refresh_token=body["refresh_token"],
        expires_at=timezone.now() + timedelta(seconds=int(body.get("expires_in", 1800))),
        tenant_id=tenant_id,
    )


class _OAuthProvider:
    name = ""
    AUTH = ""
    TOKEN = ""
    SCOPE = ""

    def __init__(self, client_id: str, client_secret: str, redirect_uri: str) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri

    def authorize_url(self, *, state: str) -> str:
        query = urlencode(
            {
                "client_id": self.client_id,
                "response_type": "code",
                "scope": self.SCOPE,
                "redirect_uri": self.redirect_uri,
                "state": state,
            }
        )
        return f"{self.AUTH}?{query}"

    def exchange_code(self, *, code: str, tenant_id: str) -> OAuthTokens:
        data = {"grant_type": "authorization_code", "code": code, "redirect_uri": self.redirect_uri}
        return _token_call(self.TOKEN, self.client_id, self.client_secret, data, tenant_id)

    def refresh(self, tokens: OAuthTokens) -> OAuthTokens:
        data = {"grant_type": "refresh_token", "refresh_token": tokens.refresh_token}
        return _token_call(self.TOKEN, self.client_id, self.client_secret, data, tokens.tenant_id)


class QuickBooksOnline(_OAuthProvider):
    name = "qbo"
    AUTH = "https://appcenter.intuit.com/connect/oauth2"
    TOKEN = "https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer"  # noqa: S105
    SCOPE = "com.intuit.quickbooks.accounting"
    API = "https://quickbooks.api.intuit.com/v3/company"

    def _headers(self, tokens: OAuthTokens) -> dict[str, str]:
        return {"Authorization": f"Bearer {tokens.access_token}", "Accept": "application/json"}

    def accounts(self, tokens: OAuthTokens) -> list[ExternalAccount]:
        try:
            r = httpx.get(
                f"{self.API}/{tokens.tenant_id}/query",
                params={"query": "select * from Account maxresults 1000"},
                headers=self._headers(tokens),
                timeout=TIMEOUT,
            )
        except httpx.HTTPError as exc:
            raise AccountingError("Could not reach QuickBooks.") from exc
        _raise_for(r)
        rows = r.json().get("QueryResponse", {}).get("Account", [])
        return [
            ExternalAccount(str(a["Id"]), str(a.get("AcctNum", "")), a["Name"], a["AccountType"])
            for a in rows
        ]

    def post_journal_entry(self, tokens: OAuthTokens, entry: JournalEntry) -> str:
        lines = [
            {
                "DetailType": "JournalEntryLineDetail",
                "Amount": _decimal(ln.debit or ln.credit),
                "Description": ln.description,
                "JournalEntryLineDetail": {
                    "PostingType": "Debit" if ln.debit else "Credit",
                    "AccountRef": {"value": ln.account_id},
                },
            }
            for ln in entry.lines
        ]
        payload = {
            "TxnDate": entry.day.isoformat(),
            "DocNumber": entry.reference[-21:],
            "PrivateNote": entry.memo,
            "Line": lines,
        }
        try:
            r = httpx.post(
                f"{self.API}/{tokens.tenant_id}/journalentry",
                params={"requestid": entry.reference[-50:]},  # QuickBooks' idempotency key
                content=_dump(payload),
                headers={**self._headers(tokens), "Content-Type": "application/json"},
                timeout=TIMEOUT,
            )
        except httpx.HTTPError as exc:
            raise AccountingError("Could not reach QuickBooks.") from exc
        _raise_for(r)
        return str(r.json()["JournalEntry"]["Id"])


class Xero(_OAuthProvider):
    name = "xero"
    AUTH = "https://login.xero.com/identity/connect/authorize"
    TOKEN = "https://identity.xero.com/connect/token"  # noqa: S105
    SCOPE = "offline_access accounting.transactions accounting.settings"
    API = "https://api.xero.com/api.xro/2.0"

    def _headers(self, tokens: OAuthTokens) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {tokens.access_token}",
            "xero-tenant-id": tokens.tenant_id,
            "Accept": "application/json",
        }

    def accounts(self, tokens: OAuthTokens) -> list[ExternalAccount]:
        try:
            r = httpx.get(f"{self.API}/Accounts", headers=self._headers(tokens), timeout=TIMEOUT)
        except httpx.HTTPError as exc:
            raise AccountingError("Could not reach Xero.") from exc
        _raise_for(r)
        return [
            ExternalAccount(
                a.get("Code") or a["AccountID"], a.get("Code", ""), a["Name"], a.get("Type", "")
            )
            for a in r.json().get("Accounts", [])
        ]

    def post_journal_entry(self, tokens: OAuthTokens, entry: JournalEntry) -> str:
        lines = [
            {
                "Description": ln.description,
                "LineAmount": _decimal(ln.debit - ln.credit),  # debits +, credits -
                "AccountCode": ln.account_id,
            }
            for ln in entry.lines
        ]
        payload = {
            "Narration": entry.memo,
            "Date": entry.day.isoformat(),
            "Status": "POSTED",
            "ManualJournalLines": lines,
        }
        try:
            r = httpx.post(
                f"{self.API}/ManualJournals",
                content=_dump(payload),
                headers={
                    **self._headers(tokens),
                    "Content-Type": "application/json",
                    "Idempotency-Key": entry.reference[-128:],
                },
                timeout=TIMEOUT,
            )
        except httpx.HTTPError as exc:
            raise AccountingError("Could not reach Xero.") from exc
        _raise_for(r)
        return str(r.json()["ManualJournals"][0]["ManualJournalID"])


def build(provider: str) -> QuickBooksOnline | Xero:
    if provider == "qbo":
        return QuickBooksOnline(
            settings.QBO_CLIENT_ID, settings.QBO_CLIENT_SECRET, settings.QBO_REDIRECT_URI
        )
    if provider == "xero":
        return Xero(
            settings.XERO_CLIENT_ID, settings.XERO_CLIENT_SECRET, settings.XERO_REDIRECT_URI
        )
    raise AccountingError("Unknown accounting provider.", retryable=False)
