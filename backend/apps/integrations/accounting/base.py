"""Accounting provider contract (INT-08): QuickBooks Online and Xero sit behind this Protocol.

Amounts are integer minor units everywhere in ORION; only the live adapters convert to the
provider's decimal representation at the wire.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol

PROVIDERS = ("qbo", "xero")


class AccountingError(Exception):
    """A provider call failed. ``retryable`` says whether trying again later may succeed."""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


class AuthExpired(AccountingError):
    """The access token was rejected; refresh it (or reconnect when the refresh token is dead)."""

    def __init__(self, message: str = "The accounting connection needs to be renewed.") -> None:
        super().__init__(message, retryable=True)


@dataclass(frozen=True)
class OAuthTokens:
    access_token: str
    refresh_token: str
    expires_at: datetime
    tenant_id: str  # QuickBooks realm id / Xero tenant id


@dataclass(frozen=True)
class ExternalAccount:
    id: str
    code: str
    name: str
    type: str


@dataclass(frozen=True)
class JournalLine:
    account_id: str
    description: str
    debit: int = 0
    credit: int = 0


@dataclass(frozen=True)
class JournalEntry:
    reference: str  # stable per location and business day: the provider-side idempotency key
    day: date
    memo: str
    currency: str
    lines: list[JournalLine] = field(default_factory=list)


class AccountingProvider(Protocol):
    name: str

    def authorize_url(self, *, state: str) -> str: ...

    def exchange_code(self, *, code: str, tenant_id: str) -> OAuthTokens:
        """Trade an OAuth authorization code for tokens. Raises ``AccountingError``."""
        ...

    def refresh(self, tokens: OAuthTokens) -> OAuthTokens: ...

    def accounts(self, tokens: OAuthTokens) -> list[ExternalAccount]: ...

    def post_journal_entry(self, tokens: OAuthTokens, entry: JournalEntry) -> str:
        """Create the entry and return the provider's id. Posting the same ``reference`` twice
        must return the same id and create nothing new."""
        ...
