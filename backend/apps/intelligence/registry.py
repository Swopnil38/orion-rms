"""What happens when a person approves a recommendation of a given kind.

Executors call the owning domain's services with the approving person as the actor, and return
a small JSON-able result (e.g. the purchase order id). Kinds without an executor are
information-only alerts: "approve" is not offered, only acknowledge (dismiss) or snooze.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

Executor = Callable[[Any, Any, dict[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class Action:
    permission: str  # the approver must hold this at the location
    run: Executor  # (recommendation, actor, payload) -> result


_actions: dict[str, Action] = {}


def register(kind: str, *, permission: str) -> Callable[[Executor], Executor]:
    def decorator(fn: Executor) -> Executor:
        _actions[kind] = Action(permission=permission, run=fn)
        return fn

    return decorator


def action_for(kind: str) -> Action | None:
    return _actions.get(kind)
