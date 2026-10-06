from __future__ import annotations

from typing import Any

from apps.accounting import services
from apps.integrations.accounting import FAKE_CODE
from apps.orders import services as orders
from apps.payments import services as payments
from apps.payments.tests.factories import open_drawer, ready_check

READER = "tmr_fake_1"
NOW = "2026-10-05 20:00:00"  # 16:00 in New York, business day 2026-10-05
LATER = "2026-10-06 15:00:00"  # the day has ended
DAY = "2026-10-05"

# ORION ledger key -> account id in the fake chart of accounts
MAPPING = {
    "tender:cash": "1000",
    "tender:card": "1010",
    "tender:external": "1020",
    "tender:house": "1200",
    "inventory": "1300",
    "tax": "2100",
    "tips": "2200",
    "sales:*": "4000",
    "service_charge": "4090",
    "refunds": "4100",
    "cogs": "5000",
    "rounding": "6990",
}


def sell_day(tenant: Any, menu: Any, *, house_account: Any = None) -> list[Any]:
    """Call inside ``freeze_time(NOW)``: a card check (tip 180) and a cash check (tip 200),
    plus a house-account check when ``house_account`` is given. Returns the closed checks."""
    server = tenant.user("server")
    loc = tenant.location
    session = open_drawer(tenant)
    closed = []
    c1 = ready_check(tenant, menu)
    payments.start_card_payment(
        location=loc, check_id=c1.id, amount=int(c1.total), tip=180, actor=server, reader_id=READER
    )
    closed.append(orders.close_check(check=_fresh(tenant, c1), actor=server))
    c2 = ready_check(tenant, menu, menu.fries, covers=2)
    payments.pay_cash(
        location=loc,
        check_id=c2.id,
        amount=int(c2.total),
        tendered=int(c2.total) + 500,
        tip=200,
        actor=server,
        drawer_id=session.drawer_id,
    )
    closed.append(orders.close_check(check=_fresh(tenant, c2), actor=server))
    if house_account is not None:
        c3 = ready_check(tenant, menu, menu.soda)
        payments.charge_house_account(
            location=loc,
            check_id=c3.id,
            account_id=house_account.id,
            amount=int(c3.total),
            actor=tenant.user("shift_manager"),
        )
        closed.append(orders.close_check(check=_fresh(tenant, c3), actor=server))
    return closed


def chart(tenant: Any) -> dict[str, Any]:
    """The org's default in-house chart of accounts (FIN-06), keyed by account code."""
    from apps.accounting import ledger_selectors, ledger_services

    ledger_services.ensure_chart(organization=tenant.org)
    return {a.code: a for a in ledger_selectors.accounts(tenant.org)}


def manual(
    tenant: Any,
    debit_code: str,
    credit_code: str,
    amount: int,
    *,
    day: Any = None,
    reference: str | None = None,
    location: Any = None,
) -> Any:
    """A two-line manual entry: Dr ``debit_code`` / Cr ``credit_code``. Call inside freeze_time."""
    from datetime import date

    from apps.accounting import ledger_services

    accounts = chart(tenant)
    return ledger_services.post_manual_entry(
        location=location or tenant.location,
        entry_date=day or date.fromisoformat(DAY),
        lines=[
            {"account_id": str(accounts[debit_code].id), "debit": amount},
            {"account_id": str(accounts[credit_code].id), "credit": amount},
        ],
        memo="Test entry",
        actor=tenant.user("owner"),
        reference=reference,
    )


def _fresh(tenant: Any, check: Any) -> Any:
    from apps.orders import selectors

    return selectors.get_check(tenant.location, check.id)


def connect_and_map(tenant: Any, provider: str = "qbo") -> None:
    owner = tenant.user("owner")
    _, state = services.authorize_url(organization=tenant.org, provider=provider)
    services.connect(
        organization=tenant.org,
        provider=provider,
        code=FAKE_CODE,
        state=state,
        tenant_id="realm-1",
        actor=owner,
    )
    services.save_mapping(
        organization=tenant.org,
        entries=[{"key": k, "account_id": v} for k, v in MAPPING.items()],
        actor=owner,
    )
