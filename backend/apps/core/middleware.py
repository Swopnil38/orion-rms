import re
from collections.abc import Callable

import structlog
from django.http import HttpRequest, HttpResponse

from .context import request_id_var
from .ids import uuid7

_VALID_ID = re.compile(r"^[A-Za-z0-9\-_.]{8,64}$")


class RequestIdMiddleware:
    """Assigns every request an ID (or accepts a sane inbound X-Request-ID) for logs and errors."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        inbound = request.headers.get("X-Request-ID", "")
        request_id = inbound if _VALID_ID.match(inbound) else str(uuid7())
        token = request_id_var.set(request_id)
        structlog.contextvars.bind_contextvars(request_id=request_id)
        try:
            response = self.get_response(request)
        finally:
            structlog.contextvars.clear_contextvars()
            request_id_var.reset(token)
        response["X-Request-ID"] = request_id
        return response
