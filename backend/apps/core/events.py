"""In-process domain event bus (Architecture §5.4).

Services call ``publish(event)``. Handlers run *after the surrounding transaction commits*
(``transaction.on_commit``), so a rolled-back write never emits events. Handlers that must be
durable enqueue a Celery task keyed by ``event.event_id``.

Handler failures are logged and never propagate back into the request that published the event.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from django.db import transaction

from .ids import uuid7

logger = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class DomainEvent:
    event_id: UUID = field(default_factory=uuid7)
    occurred_at: datetime = field(default_factory=lambda: datetime.now(UTC))


Handler = Callable[[Any], None]

_handlers: dict[type[DomainEvent], list[Handler]] = defaultdict(list)


def subscribe[E: DomainEvent](
    event_type: type[E],
) -> Callable[[Callable[[E], None]], Callable[[E], None]]:
    def decorator(fn: Callable[[E], None]) -> Callable[[E], None]:
        if fn not in _handlers[event_type]:
            _handlers[event_type].append(fn)
        return fn

    return decorator


def unsubscribe(event_type: type[DomainEvent], fn: Handler) -> None:
    if fn in _handlers[event_type]:
        _handlers[event_type].remove(fn)


def _dispatch(event: DomainEvent) -> None:
    for handler in list(_handlers.get(type(event), [])):
        try:
            handler(event)
        except Exception:
            logger.exception(
                "event handler failed",
                extra={"event": type(event).__name__, "event_id": str(event.event_id)},
            )


def publish(event: DomainEvent) -> None:
    transaction.on_commit(lambda: _dispatch(event))
