from django.apps import AppConfig


class EngagementConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.engagement"
    label = "engagement"

    def ready(self) -> None:
        from . import handlers  # noqa: F401  (domain event handlers, STOP handling, GDPR registry)
