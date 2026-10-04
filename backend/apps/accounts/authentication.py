from typing import Any

from rest_framework import authentication
from rest_framework.request import Request

from .sessions import PIN_DEVICE_KEY


class SessionAuthentication(authentication.SessionAuthentication):
    """Django session auth (CSRF enforced) where PIN sessions only work on their own device."""

    def authenticate(self, request: Request) -> tuple[Any, None] | None:
        result = super().authenticate(request)
        if result is None:
            return None
        pin_device_id = request._request.session.get(PIN_DEVICE_KEY)
        if pin_device_id is not None:
            device = getattr(request._request, "device", None)
            if device is None or str(device.pk) != pin_device_id:
                return None
        return result

    def authenticate_header(self, request: Request) -> str:
        # Makes DRF answer 401 (not 403) for unauthenticated requests.
        return 'Session realm="api"'
