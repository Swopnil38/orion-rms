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

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Inbound provider webhooks: no session or CSRF; the view must verify the provider signature.
WEBHOOK = "__webhook__"
# Reachable by anyone, signed in or not. Every PUBLIC endpoint is a deliberate decision: it must
# appear in ``PUBLIC_ENDPOINTS`` in ``tests/test_permissions_coverage.py`` with a reason, must be
# throttled, and (public/ routes) must scope all data from a slug or signed token.
# Inbound partner calls (delivery aggregators, Reserve with Google) on a tenant-less URL: no
# session or CSRF; the view must verify the per-connection signature and answer an unknown store
# exactly like a bad signature (401). tests/test_permissions_coverage.py calls every route
# carrying this marker unsigned and requires 401.
SIGNED_PARTNER = "__signed_partner__"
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
_device_resolver: Resolver | None = None


def register_resolver(fn: Resolver) -> None:
    global _resolver
    _resolver = fn


def register_device_resolver(fn: Resolver) -> None:
    """Access for a registered device with no signed-in user (KDS device-only sessions)."""
    global _device_resolver
    _device_resolver = fn


def resolve_device(request: Any, location_id: Any) -> AccessContext | None:
    if _device_resolver is None:
        return None
    return _device_resolver(request, location_id)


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


def _enforce_csrf(request: Request) -> None:
    """DRF only checks CSRF for authenticated sessions; public writes (login, PIN login, device
    registration) must not be forgeable cross-site either."""
    from django.middleware.csrf import CsrfViewMiddleware
    from rest_framework.exceptions import PermissionDenied as DRFPermissionDenied

    raw = request._request
    if getattr(raw, "_dont_enforce_csrf_checks", False):
        return
    check = CsrfViewMiddleware(lambda req: None)  # type: ignore[arg-type]
    check.process_request(raw)
    reason = check.process_view(raw, lambda req: None, (), {})  # type: ignore[arg-type,return-value]
    if reason:
        raise DRFPermissionDenied(f"CSRF failed: {reason.reason_phrase}")


class OrionPermission(BasePermission):
    def has_permission(self, request: Request, view: Any) -> bool:
        required = required_permission_for(view, request)
        if required is None:
            return False
        if required in (WEBHOOK, SIGNED_PARTNER):
            return True
        if required == PUBLIC:
            # A public write needs CSRF protection unless the view opts out with
            # ``public_no_csrf``. Opting out is only allowed for views with no ambient
            # credentials (``authentication_classes = []``): they act on a signed token or
            # slug carried in the URL, which a cross-site request cannot forge. The permission
            # coverage test enforces that pairing and an explicit allowlist.
            if (request.method or "").upper() not in SAFE_METHODS and not getattr(
                view, "public_no_csrf", False
            ):
                _enforce_csrf(request)
            return True
        location_id = view.kwargs.get("location_id") if hasattr(view, "kwargs") else None
        if not (request.user and request.user.is_authenticated):
            device_ctx = resolve_device(request, location_id) if location_id is not None else None
            if device_ctx is None or required not in device_ctx.permissions:
                from rest_framework.exceptions import NotAuthenticated

                raise NotAuthenticated()
            if (request.method or "").upper() not in SAFE_METHODS:
                _enforce_csrf(request)
            request.access = device_ctx  # type: ignore[attr-defined]
            return True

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
