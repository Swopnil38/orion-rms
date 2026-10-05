"""Idempotency-Key handling for unsafe requests (Architecture §7.2, §9).

A write sent with ``Idempotency-Key`` is processed once. Replaying the same key with the same
request returns the original response; reusing a key for a different request is rejected.
Views that create money-bearing or order records set ``idempotency_required = True``.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from typing import Any

from django.db import IntegrityError, transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone

from .errors import error_body
from .models import IdempotencyRecord

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
HEADER = "Idempotency-Key"
MAX_KEY_LENGTH = 128


def _scope(request: HttpRequest) -> str:
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        return f"user:{user.pk}"
    device = getattr(request, "device", None)
    if device is not None:
        return f"device:{device.pk}"
    session_key = request.session.session_key if hasattr(request, "session") else None
    return f"anon:{session_key or request.META.get('REMOTE_ADDR', '')}"


def _fingerprint(request: HttpRequest) -> str:
    digest = hashlib.sha256()
    digest.update(request.method.encode() if request.method else b"")
    digest.update(b"\0")
    digest.update(request.path.encode())
    digest.update(b"\0")
    digest.update(request.body)
    return digest.hexdigest()


def _view_requires_key(view_func: Callable[..., Any]) -> bool:
    cls = getattr(view_func, "cls", None) or getattr(view_func, "view_class", None)
    return bool(getattr(cls, "idempotency_required", False))


def _view_exempt(view_func: Callable[..., Any]) -> bool:
    """Views that return a secret exactly once (API keys, webhook secrets) must not have that
    response stored for replay."""
    cls = getattr(view_func, "cls", None) or getattr(view_func, "view_class", None)
    return bool(getattr(cls, "idempotency_exempt", False))


class IdempotencyMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        record: IdempotencyRecord | None = getattr(request, "_idempotency_record", None)
        if record is not None:
            if getattr(response, "streaming", False):
                # A stream has no stored body to replay; free the key rather than 500 on it.
                IdempotencyRecord.objects.filter(pk=record.pk).delete()
            elif response.status_code >= 500:
                # Let the client retry with the same key after a server failure.
                IdempotencyRecord.objects.filter(pk=record.pk).delete()
            else:
                IdempotencyRecord.objects.filter(pk=record.pk).update(
                    status_code=response.status_code,
                    response_body=bytes(response.content),
                    content_type=response.get("Content-Type", ""),
                    completed_at=timezone.now(),
                )
        return response

    def process_view(
        self,
        request: HttpRequest,
        view_func: Callable[..., Any],
        view_args: Any,
        view_kwargs: Any,
    ) -> HttpResponse | None:
        if request.method not in UNSAFE_METHODS or _view_exempt(view_func):
            return None
        key = request.headers.get(HEADER, "").strip()
        if not key:
            if _view_requires_key(view_func):
                return JsonResponse(
                    error_body("idempotency_key_required", f"{HEADER} header is required."),
                    status=400,
                )
            return None
        if len(key) > MAX_KEY_LENGTH:
            return JsonResponse(
                error_body("invalid", f"{HEADER} must be at most {MAX_KEY_LENGTH} characters."),
                status=400,
            )

        scope = _scope(request)
        fingerprint = _fingerprint(request)
        try:
            with transaction.atomic():
                record = IdempotencyRecord.objects.create(
                    scope=scope,
                    key=key,
                    method=request.method or "",
                    path=request.path[:512],
                    request_hash=fingerprint,
                )
        except IntegrityError:
            existing = IdempotencyRecord.objects.filter(scope=scope, key=key).first()
            if existing is None:  # deleted between insert attempt and read (5xx retry)
                return JsonResponse(
                    error_body("request_in_progress", "This request is already being processed."),
                    status=409,
                )
            return self._replay(existing, fingerprint)

        request._idempotency_record = record  # type: ignore[attr-defined]
        return None

    @staticmethod
    def _replay(existing: IdempotencyRecord, fingerprint: str) -> HttpResponse:
        if existing.request_hash != fingerprint:
            return JsonResponse(
                error_body(
                    "idempotency_key_reused",
                    "This Idempotency-Key was already used for a different request.",
                ),
                status=422,
            )
        if existing.completed_at is None:
            return JsonResponse(
                error_body("request_in_progress", "This request is already being processed."),
                status=409,
            )
        body = bytes(existing.response_body or b"")
        response = HttpResponse(
            body,
            status=existing.status_code or 200,
            content_type=existing.content_type or "application/json",
        )
        response["Idempotent-Replayed"] = "true"
        return response
