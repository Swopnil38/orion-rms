from __future__ import annotations

from typing import Any

from apps.accounts import services as accounts
from apps.accounts.permissions import Role
from apps.menu.tests.factories import option
from apps.orders import services
from apps.orders.models import Check


def pin_for(role: str) -> str:
    """The PIN conftest.make_tenant gives each role."""
    return f"{1000 + list(Role.values).index(role) * 111}"


def approval(tenant: Any, action: str, *, role: str = "shift_manager") -> str:
    return accounts.issue_approval(
        location=tenant.location,
        pin=pin_for(role),
        action=action,
        requested_by=tenant.user("server"),
    ).token


def burger_line(menu: Any, **extra: Any) -> dict[str, Any]:
    return {
        "item_id": menu.burger.id,
        "modifiers": [{"option_id": str(option(menu.temp, "Medium rare").id)}],
        **extra,
    }


def open_with(tenant: Any, menu: Any, *lines: dict[str, Any], **kwargs: Any) -> Check:
    check = services.open_check(location=tenant.location, actor=tenant.user("server"), **kwargs)
    if lines:
        check = services.add_items(check=check, items=list(lines), actor=tenant.user("server"))
    return check
