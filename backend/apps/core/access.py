"""Request access context and the DRF permission class every ORION endpoint uses (PLT-03).

Each view declares ``required_permissions``: a mapping from viewset action (or lower-case HTTP
method for plain APIViews) to a permission string, ``PUBLIC`` or ``AUTHENTICATED``. A missing
declaration denies the request (fail closed), and ``tests/test_permissions_coverage.py`` fails
the build.

For location-scoped URLs (``location_id`` kwarg) the user's access at that location is resolved
by the resolver that ``apps.accounts`` registers at startup. A location the user cannot reach
returns 404, never 403, so existence is not leaked (Architecture §6).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from rest_framework.permissions import BasePermission
from rest_framework.request import Request

from . import errors

PUBLIC = "__public__"
AUTHENTICATED = "__authenticated__"


@dataclass(frozen=True)
class AccessContext:
    organization: Any
    location: Any
    roles: frozenset[str] = field(default_factory=frozenset)
    permissions: frozenset[str] = field(default_factory=frozenset)


Resolver = Callable[[Request, Any], AccessContext | None]
_resolver: Resolver | None = None


def register_resolver(fn: Resolver) -> None:
    global _resolver
    _resolver = fn


def resolve(request: Request, location_id: Any) -> AccessContext | None:
    if _resolver is None:  # pragma: no cover - configuration error
        raise RuntimeError("No access resolver registered")
    return _resolver(request, location_id)


def required_permission_for(view: Any, request: Request) -> str | None:
    declared: dict[str, str] = getattr(view, "required_permissions", {}) or {}
    action = getattr(view, "action", None)
    if action and action in declared:
        return declared[action]
    method = (request.method or "").lower()
    if method in ("head", "options"):
        method = "get" if method == "head" else method
        if method == "options":
            return AUTHENTICATED
    return declared.get(method)


class OrionPermission(BasePermission):
    def has_permission(self, request: Request, view: Any) -> bool:
        required = required_permission_for(view, request)
        if required is None:
            return False
        if required == PUBLIC:
            return True
        if not (request.user and request.user.is_authenticated):
            from rest_framework.exceptions import NotAuthenticated

            raise NotAuthenticated()

        location_id = view.kwargs.get("location_id") if hasattr(view, "kwargs") else None
        if location_id is not None:
            ctx = resolve(request, location_id)
            if ctx is None:
                raise errors.NotFound()
            request.access = ctx  # type: ignore[attr-defined]
            if required == AUTHENTICATED:
                return True
            if required not in ctx.permissions:
                raise errors.PermissionDenied()
            return True

        return required == AUTHENTICATED
