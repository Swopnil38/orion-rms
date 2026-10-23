import json
import os
import subprocess
import sys

CODE = (
    "import json;from config.settings import base as s;"
    "print(json.dumps([s.CACHES['default']['OPTIONS'].get('CONNECTION_POOL_KWARGS'),"
    "s.CHANNEL_LAYERS['default']['CONFIG']['hosts'],bool(getattr(s,'CELERY_BROKER_USE_SSL',None))]))"
)


def _settings(**env: str) -> list:
    full = {**os.environ, "DJANGO_SECRET_KEY": "x", "DATABASE_URL": "sqlite:///x.db", **env}
    out = subprocess.run(  # noqa: S603 - fixed arguments, test only
        [sys.executable, "-c", CODE], env=full, capture_output=True, text=True, check=True
    ).stdout
    return json.loads(out.strip().splitlines()[-1])


def test_managed_redis_tls_verification_can_be_turned_off_only_on_request() -> None:
    url = "rediss://default:pw@cache.example.invalid:25061"
    verified = _settings(REDIS_URL=url)
    assert verified[0] is None and verified[1] == [f"{url}/2"] and verified[2] is False
    relaxed = _settings(REDIS_URL=url, REDIS_TLS_VERIFY="false")
    assert relaxed[0] == {"ssl_cert_reqs": "none"}
    assert relaxed[1] == [{"address": f"{url}/2", "ssl_cert_reqs": "none"}]
    assert relaxed[2] is True


def test_plain_redis_is_unaffected_by_the_tls_switch() -> None:
    plain = _settings(REDIS_URL="redis://redis:6379", REDIS_TLS_VERIFY="false")
    assert plain[0] is None and plain[1] == ["redis://redis:6379/2"] and plain[2] is False
