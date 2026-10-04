from typing import Any

from rest_framework import authentication
from rest_framework import exceptions as drf_exceptions
from rest_framework.request import Request

from .sessions import MFA_PENDING_KEY, PIN_DEVICE_KEY


class MfaRequired(drf_exceptions.PermissionDenied):
    default_detail = "Finish two-step sign-in to continue."
    default_code = "mfa_required"


class SessionAuthentication(authentication.SessionAuthentication):
    """Django session auth (CSRF enforced) where PIN sessions only work on their own device and
    password sessions still owing a second factor reach only views marked ``mfa_exempt``."""

    def authenticate(self, request: Request) -> tuple[Any, None] | None:
        result = super().authenticate(request)
        if result is None:
            return None
        session = request._request.session
        pin_device_id = session.get(PIN_DEVICE_KEY)
        if pin_device_id is not None:
            device = getattr(request._request, "device", None)
            if device is None or str(device.pk) != pin_device_id:
                return None
        if session.get(MFA_PENDING_KEY):
            view = (getattr(request, "parser_context", None) or {}).get("view")
            if not getattr(view, "mfa_exempt", False):
                raise MfaRequired()
        return result

    def authenticate_header(self, request: Request) -> str:
        # Makes DRF answer 401 (not 403) for unauthenticated requests.
        return 'Session realm="api"'
