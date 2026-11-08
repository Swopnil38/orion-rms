import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-secret")
os.environ.setdefault("DATABASE_URL", "postgres://orion:orion@localhost:5432/orion")

from .base import *  # noqa: F403
from .base import REST_FRAMEWORK

# Tests assume the original USD / New York fixtures regardless of the product's Nepal defaults.
ORION_DEFAULT_CURRENCY = "USD"
ORION_DEFAULT_TIMEZONE = "America/New_York"
ORION_DEFAULT_LOCALE = "en-US"

DEBUG = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
SESSION_ENGINE = "django.contrib.sessions.backends.cache"
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
CELERY_TASK_ALWAYS_EAGER = True
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
INTEGRATIONS_MODE = "fake"
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_THROTTLE_RATES": {
        "auth": "1000/min",
        "pin": "1000/min",
        "device_register": "1000/min",
        "webhook": "1000/min",
        "print_bridge": "1000/min",
        "public": "1000/min",
        "public_booking": "1000/min",
        "public_order": "1000/min",
        "public_pay": "1000/min",
        "feedback": "1000/min",
        "assistant": "1000/min",
    },
}
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
