"""Enumerate every /api/v1 route with its view class and HTTP methods, for coverage tests."""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from django.urls import URLPattern, URLResolver, get_resolver

PARAM = re.compile(r"<(?:(?P<conv>\w+):)?(?P<name>\w+)>")


@dataclass(frozen=True)
class Route:
    pattern: str
    view_class: Any
    method: str
    action: str | None

    @property
    def params(self) -> list[str]:
        return [m.group("name") for m in PARAM.finditer(self.pattern)]

    def sample_values(self) -> dict[str, Any]:
        """A random value per path parameter that matches its converter."""
        return {
            m.group("name"): 987_654_321 if m.group("conv") == "int" else uuid.uuid4()
            for m in PARAM.finditer(self.pattern)
        }

    def path(self, **values: Any) -> str:
        return "/" + PARAM.sub(lambda m: str(values[m.group("name")]), self.pattern)


def _walk(patterns: list[Any], prefix: str = "") -> Iterator[tuple[str, Any]]:
    for p in patterns:
        if isinstance(p, URLResolver):
            yield from _walk(p.url_patterns, prefix + str(p.pattern))
        elif isinstance(p, URLPattern):
            yield prefix + str(p.pattern), p.callback


def api_routes() -> list[Route]:
    routes: list[Route] = []
    for pattern, callback in _walk(get_resolver().url_patterns):
        if not pattern.startswith("api/v1/"):
            continue
        cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
        actions = getattr(callback, "actions", None)
        if actions:
            for method, action in actions.items():
                routes.append(Route(pattern, cls, method, action))
        elif cls is not None:
            for method in cls.http_method_names:
                if method in ("options", "head", "trace") or not hasattr(cls, method):
                    continue
                routes.append(Route(pattern, cls, method, None))
        else:
            routes.append(Route(pattern, None, "get", None))
    return routes
