"""The default chart of accounts for the demo organization (FIN-06 in-house ledger)."""

from typing import Any

from apps.accounting import ledger_services


def seed_accounting(org: Any, *, actor: Any = None) -> int:
    """Create the default restaurant chart of accounts. Idempotent. Returns accounts created."""
    return len(ledger_services.seed_default_chart(organization=org, actor=actor))
