import pytest


@pytest.mark.django_db
def test_error_shape_includes_request_id(api) -> None:  # type: ignore[no-untyped-def]
    response = api.get("/api/v1/auth/session")
    assert response.status_code == 401
    body = response.json()["error"]
    assert body["code"] == "not_authenticated"
    assert body["request_id"] == response["X-Request-ID"]
    assert set(body) == {"code", "message", "fields", "request_id"}


@pytest.mark.django_db
def test_validation_errors_map_to_fields(api) -> None:  # type: ignore[no-untyped-def]
    response = api.post("/api/v1/auth/login", {"email": "nope"}, format="json")
    assert response.status_code == 400
    fields = response.json()["error"]["fields"]
    assert "email" in fields and "password" in fields


def test_inbound_request_id_is_kept(api) -> None:  # type: ignore[no-untyped-def]
    response = api.get("/healthz", HTTP_X_REQUEST_ID="abc-12345678")
    assert response["X-Request-ID"] == "abc-12345678"
    assert response.json() == {"status": "ok"}


@pytest.mark.django_db
def test_readyz_checks_database_and_cache(api) -> None:  # type: ignore[no-untyped-def]
    response = api.get("/readyz")
    assert response.status_code == 200
    assert response.json()["checks"] == {"database": "ok", "cache": "ok"}


def test_health_checks_are_not_redirected_to_https_in_production(api) -> None:  # type: ignore[no-untyped-def]
    from django.test import override_settings

    from config.settings import prod

    with override_settings(
        SECURE_SSL_REDIRECT=True,
        SECURE_REDIRECT_EXEMPT=prod.SECURE_REDIRECT_EXEMPT,
        ALLOWED_HOSTS=["localhost", "testserver"],
    ):
        assert api.get("/healthz").status_code == 200
        assert api.get("/readyz").status_code in (200, 503)
        assert api.get("/api/v1/auth/login").status_code in (301, 302, 308)
