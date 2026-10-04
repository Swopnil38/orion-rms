"""Demo house accounts, operating expenses and a second location (FIN-05, POS-04, R2)."""

from datetime import time
from typing import Any

from django.utils import timezone

from apps.accounts.models import User
from apps.core.time import business_day
from apps.finance import selectors as finance_selectors
from apps.finance import services as finance
from apps.payments import selectors as payment_selectors
from apps.payments import services as payments
from apps.tenancy import services as tenancy
from apps.tenancy.models import Location

HOUSE_ACCOUNTS = [
    ("Harbor Realty", "Priya Shah", "accounts@harbor-realty.example", 250_000),
    ("City Catering Co.", "Marcus Lee", "ap@citycatering.example", 100_000),
]
EXPENSES = [
    ("rent", 6_200_00, "Lease"),
    ("utilities", 1_450_00, "Power, gas and water"),
    ("marketing", 600_00, "Local ads"),
    ("repairs", 240_00, "Walk-in cooler service"),
]


def seed_finance(org: Any, location: Any, *, actor: User | None) -> Location:
    existing = {a.name for a in payment_selectors.house_accounts(org)}
    for name, contact, email, limit in HOUSE_ACCOUNTS:
        if name not in existing:
            payments.save_house_account(
                organization=org,
                data={
                    "name": name,
                    "contact_name": contact,
                    "email": email,
                    "credit_limit": limit,
                },
                actor=actor,
            )
    month = business_day(location, timezone.now()).strftime("%Y-%m")
    have = {e.note for e in finance_selectors.expenses(location)}
    for category, amount, note in EXPENSES:
        if note not in have:
            finance.save_expense(
                location=location,
                data={"category": category, "amount": amount, "month": month, "note": note},
                actor=actor,
            )
    uptown = Location.objects.filter(organization=org, slug="uptown").first()
    if uptown is None:
        uptown = tenancy.create_location(
            brand=location.brand,
            name="Demo Bistro Uptown",
            slug="uptown",
            business_day_cutoff=time(4, 0),
        )
    return uptown
