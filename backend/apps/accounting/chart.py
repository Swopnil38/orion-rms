"""The default restaurant chart of accounts (FIN-06) and the ledger-key rules.

Every account carries a ``system_key`` when auto-posting needs to find it: the keys of
``journal.STATIC_KEYS``, ``sales:<category>`` / ``sales:*`` and ``expense:<category>``. Codes
5000-5999 are cost of sales (COGS); other expense accounts are operating expenses.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import journal
from .models import AccountType

EXPENSE_PREFIX = "expense:"
COGS_RANGE = ("5000", "5999")
CATEGORY_SALES_FIRST = 4010  # per-category sales accounts are created 4010..4089 on demand
CATEGORY_SALES_LAST = 4089

# Finance's expense categories (apps.finance.models.ExpenseCategory values); kept as plain
# strings so accounting never imports finance models.
EXPENSE_KEYS: dict[str, str] = {
    "expense:rent": "Rent",
    "expense:utilities": "Utilities",
    "expense:marketing": "Marketing",
    "expense:repairs": "Repairs and maintenance",
    "expense:supplies": "Supplies",
    "expense:other": "Other operating expenses",
}


def is_valid_system_key(key: str) -> bool:
    return journal.is_valid_key(key) or key in EXPENSE_KEYS


@dataclass(frozen=True)
class DefaultAccount:
    code: str
    name: str
    type: str
    system_key: str = ""


A, L, E, R, X = (
    AccountType.ASSET,
    AccountType.LIABILITY,
    AccountType.EQUITY,
    AccountType.REVENUE,
    AccountType.EXPENSE,
)

DEFAULT_CHART: tuple[DefaultAccount, ...] = (
    DefaultAccount("1000", "Cash", A, "tender:cash"),
    DefaultAccount("1010", "Card clearing", A, "tender:card"),
    DefaultAccount("1020", "Other tenders clearing", A, "tender:external"),
    DefaultAccount("1200", "House accounts receivable", A, "tender:house"),
    DefaultAccount("1300", "Inventory", A, "inventory"),
    DefaultAccount("2100", "Sales tax payable", L, "tax"),
    DefaultAccount("2200", "Tips payable", L, "tips"),
    DefaultAccount("3000", "Owner equity", E),
    DefaultAccount("3100", "Retained earnings", E),
    DefaultAccount("4000", "Sales", R, journal.SALES_DEFAULT),
    DefaultAccount("4090", "Service charges", R, "service_charge"),
    DefaultAccount("4900", "Refunds (contra revenue)", R, "refunds"),
    DefaultAccount("5000", "Cost of goods sold", X, "cogs"),
    DefaultAccount("6000", "Labor", X),
    DefaultAccount("6100", "Rent", X, "expense:rent"),
    DefaultAccount("6200", "Utilities", X, "expense:utilities"),
    DefaultAccount("6300", "Supplies", X, "expense:supplies"),
    DefaultAccount("6400", "Marketing", X, "expense:marketing"),
    DefaultAccount("6500", "Repairs and maintenance", X, "expense:repairs"),
    DefaultAccount("6900", "Other operating expenses", X, "expense:other"),
    DefaultAccount("6990", "Cash over/short", X, "rounding"),
)


def is_cogs(code: str, type_: str) -> bool:
    return type_ == AccountType.EXPENSE and COGS_RANGE[0] <= code <= COGS_RANGE[1]
