from __future__ import annotations

from typing import Any

from apps.orders import services as orders
from apps.payments import services


def ready_check(tenant: Any, menu: Any, *items: Any, sent: bool = True, **kwargs: Any) -> Any:
    """An open check with the given menu items (default: fries + soda), sent to the kitchen."""
    server = tenant.user("server")
    check = orders.open_check(location=tenant.location, actor=server, **kwargs)
    lines = [{"item_id": i.id} for i in (items or (menu.fries, menu.soda))]
    check = orders.add_items(check=check, items=lines, actor=server)
    if sent:
        check = orders.send_items(check=check, actor=server)
    return check


def open_drawer(tenant: Any, opening_float: int = 20_000) -> Any:
    drawer = services.save_drawer(location=tenant.location, name="Drawer 1")
    return services.open_drawer(
        location=tenant.location,
        drawer_id=drawer.id,
        opening_float=opening_float,
        actor=tenant.user("shift_manager"),
    )
