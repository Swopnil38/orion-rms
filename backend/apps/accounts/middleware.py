from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponse

from apps.tenancy import selectors as tenancy_selectors
from apps.tenancy import services as tenancy_services


class DeviceMiddleware:
    """Attaches the registered device (from its HttpOnly cookie) to the request, if any."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        token = request.COOKIES.get(settings.ORION_DEVICE_COOKIE, "")
        device = tenancy_selectors.active_device_by_token(token) if token else None
        request.device = device  # type: ignore[attr-defined]
        if device is not None:
            tenancy_services.touch_device(device=device)
        return self.get_response(request)
