"""FIN-06 in-house ledger: the chart of accounts."""

from __future__ import annotations

from datetime import date

import pytest
from django.db import IntegrityError, transaction
from freezegun import freeze_time

from apps.accounting import chart as chart_rules
from apps.accounting import journal, ledger_selectors, ledger_services
from apps.accounting.models import Account, AccountType
from apps.audit.models import AuditEntry
from apps.core import errors

from .factories import LATER, chart

pytestmark = pytest.mark.django_db


def test_fin06_default_chart_is_created_lazily_and_only_once(tenant_a) -> None:
    assert not ledger_selectors.has_chart(tenant_a.org)
    accounts = chart(tenant_a)
    assert len(accounts) == len(chart_rules.DEFAULT_CHART)
    ledger_services.ensure_chart(organization=tenant_a.org)
    assert Account.objects.filter(organization=tenant_a.org).count() == len(accounts)
    assert ledger_services.seed_default_chart(organization=tenant_a.org) == []  # idempotent


def test_fin06_default_chart_covers_the_restaurant_basics(tenant_a) -> None:
    names = {a.name for a in chart(tenant_a).values()}
    for wanted in (
        "Cash",
        "Card clearing",
        "House accounts receivable",
        "Inventory",
        "Sales tax payable",
        "Tips payable",
        "Service charges",
        "Cost of goods sold",
        "Labor",
        "Rent",
        "Utilities",
        "Supplies",
        "Marketing",
        "Cash over/short",
        "Owner equity",
        "Retained earnings",
    ):
        assert wanted in names, wanted


def test_fin06_every_journal_key_resolves_to_an_account_without_manual_mapping(tenant_a) -> None:
    chart(tenant_a)
    keys = ledger_selectors.account_keys(tenant_a.org)
    for key in journal.STATIC_KEYS:
        assert ledger_selectors.resolve_key(keys, key) is not None, key
    # Any menu category falls back to the sales account.
    assert ledger_selectors.resolve_key(keys, "sales:Desserts").system_key == "sales:*"  # type: ignore[union-attr]
    for key in chart_rules.EXPENSE_KEYS:
        assert key in keys


def test_fin06_chart_is_per_organization(tenant_a, tenant_b) -> None:
    a, b = chart(tenant_a), chart(tenant_b)
    assert {x.id for x in a.values()}.isdisjoint({x.id for x in b.values()})
    assert Account.objects.filter(organization=tenant_a.org).count() == len(a)


def test_fin06_create_account_validates_and_audits(tenant_a) -> None:
    owner = tenant_a.user("owner")
    acct = ledger_services.create_account(
        organization=tenant_a.org, code="6150", name="Insurance", type="expense", actor=owner
    )
    assert acct.is_active and acct.system_key == ""
    assert AuditEntry.objects.filter(action="accounting.account_created").exists()
    with pytest.raises(errors.ValidationError) as dup:
        ledger_services.create_account(
            organization=tenant_a.org, code="6150", name="Again", type="expense", actor=owner
        )
    assert "code" in dup.value.fields
    for bad in ({"code": "bad code!", "name": "x"}, {"code": "7000", "name": " "}):
        with pytest.raises(errors.ValidationError):
            ledger_services.create_account(
                organization=tenant_a.org, type="expense", actor=owner, **bad
            )
    with pytest.raises(errors.ValidationError):
        ledger_services.create_account(
            organization=tenant_a.org, code="7001", name="X", type="nope", actor=owner
        )
    with pytest.raises(errors.ValidationError) as key:  # the cash key already has an account
        ledger_services.create_account(
            organization=tenant_a.org,
            code="7002",
            name="X",
            type="asset",
            system_key="tender:cash",
            actor=owner,
        )
    assert "system_key" in key.value.fields


def test_fin06_code_and_system_key_are_unique_in_the_database(tenant_a) -> None:
    chart(tenant_a)
    with pytest.raises(IntegrityError), transaction.atomic():
        Account.objects.create(
            organization=tenant_a.org, code="1000", name="Dup", type=AccountType.ASSET
        )
    with pytest.raises(IntegrityError), transaction.atomic():
        Account.objects.create(
            organization=tenant_a.org,
            code="1999",
            name="Dup",
            type=AccountType.ASSET,
            system_key="tender:cash",
        )


def test_fin06_rename_and_deactivate(tenant_a) -> None:
    owner = tenant_a.user("owner")
    accounts = chart(tenant_a)
    acct = ledger_services.create_account(
        organization=tenant_a.org, code="6150", name="Insurance", type="expense", actor=owner
    )
    renamed = ledger_services.rename_account(account=acct, name="Business insurance", actor=owner)
    assert renamed.name == "Business insurance"
    off = ledger_services.set_account_active(account=acct, active=False, actor=owner)
    assert off.is_active is False
    on = ledger_services.set_account_active(account=acct, active=True, actor=owner)
    assert on.is_active is True
    # An account that auto-posting uses cannot be switched off.
    with pytest.raises(errors.BusinessRuleViolation) as used:
        ledger_services.set_account_active(account=accounts["1000"], active=False, actor=owner)
    assert used.value.code == "account_in_use"
    actions = set(AuditEntry.objects.values_list("action", flat=True))
    assert {"accounting.account_renamed", "accounting.account_deactivated"} <= actions


def test_fin06_account_with_a_balance_cannot_be_deactivated(tenant_a) -> None:

    owner = tenant_a.user("owner")
    acct = ledger_services.create_account(
        organization=tenant_a.org, code="6150", name="Insurance", type="expense", actor=owner
    )
    accounts = chart(tenant_a)

    with freeze_time(LATER):
        ledger_services.post_manual_entry(
            location=tenant_a.location,
            entry_date=date(2026, 10, 5),
            lines=[
                {"account_id": str(acct.id), "debit": 500},
                {"account_id": str(accounts["1000"].id), "credit": 500},
            ],
            memo="Premium",
            actor=owner,
        )
    with pytest.raises(errors.BusinessRuleViolation) as exc:
        ledger_services.set_account_active(account=acct, active=False, actor=owner)
    assert exc.value.code == "account_has_balance"


def test_fin06_inactive_account_refuses_new_postings(tenant_a) -> None:

    owner = tenant_a.user("owner")
    acct = ledger_services.create_account(
        organization=tenant_a.org, code="6150", name="Insurance", type="expense", actor=owner
    )
    ledger_services.set_account_active(account=acct, active=False, actor=owner)
    accounts = chart(tenant_a)
    with freeze_time(LATER), pytest.raises(errors.ValidationError):
        ledger_services.post_manual_entry(
            location=tenant_a.location,
            entry_date=date(2026, 10, 5),
            lines=[
                {"account_id": str(acct.id), "debit": 500},
                {"account_id": str(accounts["1000"].id), "credit": 500},
            ],
            memo="Premium",
            actor=owner,
        )
