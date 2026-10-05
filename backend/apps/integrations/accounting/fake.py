from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from django.utils import timezone

from .base import (
    AccountingError,
    AuthExpired,
    ExternalAccount,
    JournalEntry,
    OAuthTokens,
)

FAKE_CODE = "fake-code"

CHART = [
    ExternalAccount("1000", "1000", "Cash on hand", "Bank"),
    ExternalAccount("1010", "1010", "Card clearing", "Bank"),
    ExternalAccount("1020", "1020", "Other tenders clearing", "Bank"),
    ExternalAccount("1200", "1200", "Accounts receivable (house accounts)", "AccountsReceivable"),
    ExternalAccount("1300", "1300", "Inventory", "OtherCurrentAsset"),
    ExternalAccount("2100", "2100", "Sales tax payable", "OtherCurrentLiability"),
    ExternalAccount("2200", "2200", "Tips payable", "OtherCurrentLiability"),
    ExternalAccount("4000", "4000", "Food sales", "Income"),
    ExternalAccount("4010", "4010", "Beverage sales", "Income"),
    ExternalAccount("4090", "4090", "Service charges", "Income"),
    ExternalAccount("4100", "4100", "Refunds and returns", "Income"),
    ExternalAccount("5000", "5000", "Cost of goods sold", "CostOfGoodsSold"),
    ExternalAccount("6990", "6990", "Cash over/short and rounding", "Expense"),
]


@dataclass
class FakeAccounting:
    """In-memory QuickBooks/Xero for tests and local development.

    Entries are kept by ``reference`` so a repeated post returns the same id (idempotent).
    ``fail_next`` makes the next N posts fail; ``access_expired`` makes calls raise
    ``AuthExpired`` until the token is refreshed.
    """

    name: str = "qbo"
    entries: dict[str, JournalEntry] = field(default_factory=dict)
    ids: dict[str, str] = field(default_factory=dict)
    post_calls: int = 0
    refresh_calls: int = 0
    failures_left: int = 0
    failure_retryable: bool = True
    access_expired: bool = False
    chart: list[ExternalAccount] = field(default_factory=lambda: list(CHART))

    def reset(self) -> None:
        self.entries.clear()
        self.ids.clear()
        self.post_calls = self.refresh_calls = self.failures_left = 0
        self.failure_retryable = True
        self.access_expired = False
        self.chart = list(CHART)

    def fail_next(self, count: int = 1, *, retryable: bool = True) -> None:
        self.failures_left = count
        self.failure_retryable = retryable

    def authorize_url(self, *, state: str) -> str:
        return f"https://fake-accounting.invalid/{self.name}/authorize?state={state}"

    def _tokens(self, tenant_id: str, suffix: str) -> OAuthTokens:
        return OAuthTokens(
            access_token=f"fake-access-{suffix}",
            refresh_token=f"fake-refresh-{suffix}",
            expires_at=timezone.now() + timedelta(hours=1),
            tenant_id=tenant_id,
        )

    def exchange_code(self, *, code: str, tenant_id: str) -> OAuthTokens:
        if code != FAKE_CODE:
            raise AccountingError("The authorization code was rejected.", retryable=False)
        return self._tokens(tenant_id or "fake-tenant", "1")

    def refresh(self, tokens: OAuthTokens) -> OAuthTokens:
        self.refresh_calls += 1
        self.access_expired = False
        return self._tokens(tokens.tenant_id, str(self.refresh_calls + 1))

    def _check_auth(self, tokens: OAuthTokens) -> None:
        if self.access_expired:
            raise AuthExpired()

    def accounts(self, tokens: OAuthTokens) -> list[ExternalAccount]:
        self._check_auth(tokens)
        return list(self.chart)

    def post_journal_entry(self, tokens: OAuthTokens, entry: JournalEntry) -> str:
        self._check_auth(tokens)
        self.post_calls += 1
        if self.failures_left > 0:
            self.failures_left -= 1
            raise AccountingError(
                "The accounting service is unavailable.", retryable=self.failure_retryable
            )
        if entry.reference in self.ids:
            return self.ids[entry.reference]
        external_id = f"JE-{len(self.ids) + 1}"
        self.ids[entry.reference] = external_id
        self.entries[entry.reference] = entry
        return external_id
