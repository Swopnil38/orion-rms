"""Settings shared by every environment. Values come from the environment (django-environ)."""

from datetime import timedelta
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR.parent / ".env", overwrite=False)

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=["http://localhost:3000"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "channels",
    "django_celery_beat",
    "apps.core",
    "apps.tenancy",
    "apps.accounts",
    "apps.audit",
    "apps.integrations",
    "apps.notifications",
    "apps.menu",
    "apps.guests",
    "apps.inventory",
    "apps.floor",
    "apps.orders",
    "apps.payments",
    "apps.kitchen",
    "apps.engagement",
    "apps.display",
    "apps.partners",
    "apps.printing",
    "apps.staff",
    "apps.reporting",
    "apps.intelligence",
    "apps.finance",
    "apps.assistant",
    "apps.public",
    "apps.publicapi",
    "apps.accounting",
]

MIDDLEWARE = [
    "apps.core.middleware.RequestIdMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.accounts.middleware.DeviceMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.idempotency.IdempotencyMiddleware",
]

ROOT_URLCONF = "config.urls"
ASGI_APPLICATION = "config.asgi.application"
WSGI_APPLICATION = None

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["ATOMIC_REQUESTS"] = False
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REDIS_URL = env("REDIS_URL", default="redis://localhost:6379")
# Managed Redis/Valkey (DigitalOcean, Upstash) is rediss:// with the provider's own certificate
# authority. Set REDIS_TLS_VERIFY=false only inside a provider's private network.
REDIS_TLS_VERIFY = env.bool("REDIS_TLS_VERIFY", default=True)
_REDIS_TLS_NO_VERIFY = REDIS_URL.startswith("rediss://") and not REDIS_TLS_VERIFY
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": f"{REDIS_URL}/1",
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            **(
                {"CONNECTION_POOL_KWARGS": {"ssl_cert_reqs": "none"}}
                if _REDIS_TLS_NO_VERIFY
                else {}
            ),
        },
    }
}
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [
                {"address": f"{REDIS_URL}/2", "ssl_cert_reqs": "none"}
                if _REDIS_TLS_NO_VERIFY
                else f"{REDIS_URL}/2"
            ]
        },
    }
}
CELERY_BROKER_URL = f"{REDIS_URL}/0"
if _REDIS_TLS_NO_VERIFY:
    import ssl as _ssl

    CELERY_BROKER_USE_SSL = {"ssl_cert_reqs": _ssl.CERT_NONE}
CELERY_RESULT_BACKEND = None
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"
# Periodic jobs (synced into django-celery-beat's tables at beat start-up).
CELERY_BEAT_SCHEDULE = {
    "purge-idempotency-records": {
        "task": "apps.core.tasks.purge_idempotency_records",
        "schedule": 3600,
    },
    "send-reservation-reminders": {
        "task": "apps.floor.tasks.send_reservation_reminders",
        "schedule": 900,
    },
    "expire-online-payments": {
        "task": "apps.payments.tasks.expire_online_payments",
        "schedule": 300,
    },
    "expire-unconfirmed-deposits": {
        "task": "apps.public.tasks.expire_unconfirmed_deposits",
        "schedule": 300,
    },
    "fire-due-courses": {
        "task": "apps.orders.tasks.fire_due_courses",
        "schedule": 30,
    },
    "partners-process-outbound": {
        "task": "apps.partners.tasks.process_outbound_jobs",
        "schedule": 60,
    },
    "partners-purge-nonces": {
        "task": "apps.partners.tasks.purge_signed_nonces",
        "schedule": 3600,
    },
    "partners-refresh-google-feeds": {
        "task": "apps.partners.tasks.refresh_google_feeds",
        "schedule": 3600,
    },
    "send-eod-reports": {
        "task": "apps.reporting.tasks.send_eod_reports",
        "schedule": 1800,
    },
    "intelligence-daily-rules": {
        "task": "apps.intelligence.tasks.run_daily_rules",
        "schedule": 1800,
    },
    "atlas-nightly": {
        "task": "apps.intelligence.tasks.run_atlas",
        "schedule": 1800,
    },
    "vanguard-weekly-draft": {
        "task": "apps.intelligence.tasks.run_weekly_schedule",
        "schedule": 3600,
    },
    "expire-recommendations": {
        "task": "apps.intelligence.tasks.expire_recommendations",
        "schedule": 900,
    },
    "engagement-send-feedback": {
        "task": "apps.engagement.tasks.send_due_feedback_requests",
        "schedule": 300,
    },
    "engagement-process-campaigns": {
        "task": "apps.engagement.tasks.process_due_campaigns",
        "schedule": 300,
    },
    "intelligence-pulse-daily": {
        "task": "apps.intelligence.tasks.run_pulse",
        "schedule": 3600,
    },
    "webhook-retry-due": {
        "task": "apps.publicapi.tasks.retry_due_deliveries",
        "schedule": 60,
    },
    "accounting-sync-closed-days": {
        "task": "apps.accounting.tasks.sync_closed_days",
        "schedule": 1800,
    },
    "accounting-post-closed-days": {
        "task": "apps.accounting.tasks.post_closed_days",
        "schedule": 3600,
    },
    "accounting-post-missing-expenses": {
        "task": "apps.accounting.tasks.post_missing_expenses",
        "schedule": 3600,
    },
    "intelligence-live-rules": {
        "task": "apps.intelligence.tasks.run_live_rules",
        "schedule": 60,
    },
}
CELERY_TIMEZONE = "UTC"

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["django.contrib.auth.backends.ModelBackend"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Sessions live in Redis; back-office sessions expire after 12 h idle (Architecture §6).
SESSION_ENGINE = "django.contrib.sessions.backends.cache"
SESSION_COOKIE_AGE = int(timedelta(hours=12).total_seconds())
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False  # the frontend reads it to send X-CSRFToken

# PIN sessions on a registered device last 8 h (Architecture §6).
ORION_PIN_SESSION_SECONDS = int(timedelta(hours=8).total_seconds())
ORION_DEVICE_COOKIE = "orion_device"
ORION_DEVICE_COOKIE_AGE = int(timedelta(days=365).total_seconds())
ORION_DEVICE_CODE_TTL = timedelta(minutes=15)
# Login lockout (PLT-02): 5 failures per 15 minutes per account + IP.
ORION_LOGIN_MAX_FAILURES = 5
ORION_LOGIN_WINDOW_SECONDS = 15 * 60
# MFA (TOTP) step-up on password login (PLT-02 R2) for anyone holding one of these roles
# anywhere. PIN device sign-in is never affected.
MFA_REQUIRED_ROLES = env.list("MFA_REQUIRED_ROLES", default=["owner", "gm"])
MFA_ISSUER = env("MFA_ISSUER", default="ORION")
# Wrong TOTP / recovery codes: 5 per 15 minutes per user, then locked for the window.
MFA_MAX_FAILURES = 5
MFA_WINDOW_SECONDS = 15 * 60
ORION_IDEMPOTENCY_TTL = timedelta(hours=48)
ORION_FRONTEND_URL = env("ORION_FRONTEND_URL", default="http://localhost:3000")

# Product defaults that are still open questions with the owner (PRD §7). Locations
# override these; they only seed new locations.
ORION_DEFAULT_CURRENCY = env("ORION_DEFAULT_CURRENCY", default="USD")
# Fernet key for encrypted documents; derived from SECRET_KEY when empty (local/test only).
ORION_FIELD_ENCRYPTION_KEY = env("ORION_FIELD_ENCRYPTION_KEY", default="")

# Files: S3 (MinIO locally) when configured, private, signed URLs only (Architecture §2.1).
AWS_S3_ENDPOINT_URL = env("AWS_S3_ENDPOINT_URL", default="") or None
AWS_STORAGE_BUCKET_NAME = env("AWS_STORAGE_BUCKET_NAME", default="orion")
AWS_DEFAULT_ACL = None
AWS_QUERYSTRING_AUTH = True
AWS_QUERYSTRING_EXPIRE = 300
STORAGES = {
    "default": {
        "BACKEND": "storages.backends.s3.S3Storage"
        if AWS_S3_ENDPOINT_URL or env("AWS_ACCESS_KEY_ID", default="")
        else "django.core.files.storage.FileSystemStorage"
    },
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
MEDIA_ROOT = env("MEDIA_ROOT", default=str(BASE_DIR / "media"))
ORION_DEFAULT_TIMEZONE = env("ORION_DEFAULT_TIMEZONE", default="America/New_York")
ORION_DEFAULT_LOCALE = env("ORION_DEFAULT_LOCALE", default="en-US")

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

EMAIL_BACKEND = env("EMAIL_BACKEND", default="django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = env("EMAIL_HOST", default="localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=1025)
# SMTP login for a relay such as Brevo (smtp-relay.brevo.com:587, STARTTLS). Empty locally.
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=False)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="ORION <no-reply@orion.local>")

INTEGRATIONS_MODE = env("INTEGRATIONS_MODE", default="fake")
# Shared secret the fake adapters expect on inbound webhooks (local/test only).
ORION_FAKE_WEBHOOK_SECRET = env("ORION_FAKE_WEBHOOK_SECRET", default="fake-webhook-secret")
QBO_CLIENT_ID = env("QBO_CLIENT_ID", default="")
QBO_CLIENT_SECRET = env("QBO_CLIENT_SECRET", default="")
QBO_REDIRECT_URI = env("QBO_REDIRECT_URI", default="")
XERO_CLIENT_ID = env("XERO_CLIENT_ID", default="")
XERO_CLIENT_SECRET = env("XERO_CLIENT_SECRET", default="")
XERO_REDIRECT_URI = env("XERO_REDIRECT_URI", default="")
TWILIO_ACCOUNT_SID = env("TWILIO_ACCOUNT_SID", default="")
TWILIO_AUTH_TOKEN = env("TWILIO_AUTH_TOKEN", default="")
TWILIO_FROM_NUMBER = env("TWILIO_FROM_NUMBER", default="")
STRIPE_SECRET_KEY = env("STRIPE_SECRET_KEY", default="")
STRIPE_WEBHOOK_SECRET = env("STRIPE_WEBHOOK_SECRET", default="")
# Shown to guests so the Stripe Payment Element can load (public by design).
STRIPE_PUBLISHABLE_KEY = env("STRIPE_PUBLISHABLE_KEY", default="pk_test_fake")
# Cloudflare Turnstile (public booking form CAPTCHA); the site key is for the frontend.
CAPTCHA_SECRET_KEY = env("CAPTCHA_SECRET_KEY", default="")
CAPTCHA_SITE_KEY = env("CAPTCHA_SITE_KEY", default="")
# ORION Assistant (AI-ASSIST-01) on the Anthropic Claude API (INT-06).
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY", default="")
ANTHROPIC_MODEL = env("ANTHROPIC_MODEL", default="claude-sonnet-5-5")
ANTHROPIC_TIMEOUT_SECONDS = env.int("ANTHROPIC_TIMEOUT_SECONDS", default=30)
ASSISTANT_MONTHLY_TOKEN_BUDGET = env.int("ASSISTANT_MONTHLY_TOKEN_BUDGET", default=2_000_000)
ASSISTANT_MAX_TOOL_ROUNDS = env.int("ASSISTANT_MAX_TOOL_ROUNDS", default=5)
ASSISTANT_MAX_TOKENS = env.int("ASSISTANT_MAX_TOKENS", default=8000)
ASSISTANT_TURN_SECONDS = env.int("ASSISTANT_TURN_SECONDS", default=90)
# Staging: only these email addresses / phone numbers receive real messages (comma-separated).
ORION_OUTBOUND_ALLOWLIST = env.list("ORION_OUTBOUND_ALLOWLIST", default=[])
# ATLAS holiday adjustment (apps/intelligence/atlas/holidays.py): "us" or "none", and
# per-holiday demand multipliers overriding the built-in ones, e.g. {"thanksgiving": "0.4"}.
ATLAS_HOLIDAY_CALENDAR = env("ATLAS_HOLIDAY_CALENDAR", default="us")
ATLAS_HOLIDAY_FACTORS: dict[str, str] = {}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["apps.accounts.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["apps.core.access.OrionPermission"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.CursorPagination",
    "PAGE_SIZE": 50,
    "EXCEPTION_HANDLER": "apps.core.errors.exception_handler",
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_THROTTLE_RATES": {
        "auth": "20/min",
        "pin": "30/min",
        "device_register": "10/min",
        "webhook": "600/min",
        "print_bridge": "300/min",
        "public": "60/min",
        "public_booking": "10/min",
        "public_order": "20/min",
        "public_pay": "20/min",
        "feedback": "30/min",
        "assistant": "20/min",
    },
}

SPECTACULAR_SETTINGS = {
    "TITLE": "ORION API",
    "DESCRIPTION": "ORION restaurant operating system API.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "APPEND_COMPONENTS": {
        "securitySchemes": {
            "bearerAuth": {
                "type": "http",
                "scheme": "bearer",
                "description": "Public API key: `Authorization: Bearer ok_...`",
            }
        }
    },
    "ENUM_NAME_OVERRIDES": {
        "WebhookDeliveryStatusEnum": "apps.publicapi.models.DeliveryStatus",
        "JournalSyncStatusEnum": "apps.accounting.models.SyncStatus",
        "DeviceKindEnum": "apps.tenancy.models.DeviceKind",
        "PurchaseOrderStatusEnum": "apps.inventory.models.POStatus",
        "StockCountStatusEnum": "apps.inventory.models.CountStatus",
        "MovementKindEnum": "apps.inventory.models.MovementKind",
        "DiscountKindEnum": "apps.orders.models.DiscountKind",
        "ReasonKindEnum": "apps.orders.models.ReasonKind",
        "ExpenseCategoryEnum": "apps.finance.models.ExpenseCategory",
        "IngredientCategoryEnum": "apps.inventory.models.IngredientCategory",
        "AccountingProviderEnum": "apps.accounting.models.Provider",
        "PartnerProviderEnum": "apps.partners.models.Provider",
        "DepositStatusEnum": "apps.public.models.DepositStatus",
        "GuestOrderStatusEnum": "apps.public.models.GuestOrderStatus",
        "PrintJobStatusEnum": "apps.printing.models.JobStatus",
        "PrintJobKindEnum": "apps.printing.models.JobKind",
        "PrinterKindEnum": "apps.printing.models.PrinterKind",
    },
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"json": {"()": "config.logging.json_formatter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
}
