"""Idempotency-Key semantics (Architecture §7.2): replays return the original response."""

from typing import Any

import pytest
from django.http import HttpRequest, JsonResponse, StreamingHttpResponse
from django.test import RequestFactory
from django.views import View

from apps.core.idempotency import IdempotencyMiddleware
from apps.core.models import IdempotencyRecord


class Counter:
    calls = 0


class CreateThing(View):
    idempotency_required = True

    def post(self, request: HttpRequest) -> JsonResponse:
        Counter.calls += 1
        return JsonResponse({"n": Counter.calls}, status=201)


class Explodes(View):
    def post(self, request: HttpRequest) -> JsonResponse:
        Counter.calls += 1
        return JsonResponse({"error": "boom"}, status=500)


class Streams(View):
    def post(self, request: HttpRequest) -> StreamingHttpResponse:
        Counter.calls += 1
        return StreamingHttpResponse(iter([b"data: hi\n\n"]), content_type="text/event-stream")


def _run(view_cls: Any, key: str | None, body: bytes = b'{"a":1}') -> Any:
    factory = RequestFactory()
    headers = {"HTTP_IDEMPOTENCY_KEY": key} if key else {}
    request = factory.post("/thing", data=body, content_type="application/json", **headers)
    from django.contrib.auth.models import AnonymousUser

    request.user = AnonymousUser()
    view = view_cls.as_view()

    def get_response(req: HttpRequest) -> Any:
        short = middleware.process_view(req, view, (), {})
        return short if short is not None else view(req)

    middleware = IdempotencyMiddleware(get_response)
    return middleware(request)


@pytest.fixture(autouse=True)
def _reset() -> None:
    Counter.calls = 0


@pytest.mark.django_db
def test_replay_returns_original_response_without_rerunning() -> None:
    first = _run(CreateThing, "key-1")
    second = _run(CreateThing, "key-1")
    assert first.status_code == second.status_code == 201
    assert first.content == second.content
    assert second["Idempotent-Replayed"] == "true"
    assert Counter.calls == 1


@pytest.mark.django_db
def test_key_reused_with_different_body_is_rejected() -> None:
    _run(CreateThing, "key-2", b'{"a":1}')
    response = _run(CreateThing, "key-2", b'{"a":2}')
    assert response.status_code == 422
    assert b"idempotency_key_reused" in response.content
    assert Counter.calls == 1


@pytest.mark.django_db
def test_required_key_missing_is_rejected() -> None:
    response = _run(CreateThing, None)
    assert response.status_code == 400
    assert Counter.calls == 0


@pytest.mark.django_db
def test_in_progress_duplicate_gets_409() -> None:
    IdempotencyRecord.objects.create(
        scope="anon:127.0.0.1", key="key-3", method="POST", path="/thing", request_hash="x"
    )
    import hashlib

    digest = hashlib.sha256(b'POST\x00/thing\x00{"a":1}').hexdigest()
    IdempotencyRecord.objects.filter(key="key-3").update(request_hash=digest)
    response = _run(CreateThing, "key-3")
    assert response.status_code == 409
    assert Counter.calls == 0


@pytest.mark.django_db
def test_server_error_frees_the_key_for_retry() -> None:
    _run(Explodes, "key-4")
    _run(Explodes, "key-4")
    assert Counter.calls == 2
    assert not IdempotencyRecord.objects.filter(key="key-4").exists()


@pytest.mark.django_db
def test_streaming_response_is_not_stored_and_frees_the_key() -> None:
    response = _run(Streams, "key-5")
    assert response.status_code == 200
    assert not IdempotencyRecord.objects.filter(key="key-5").exists()
