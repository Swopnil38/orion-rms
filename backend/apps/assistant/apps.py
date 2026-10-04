from django.apps import AppConfig


class AssistantConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.assistant"
    label = "assistant"

    def ready(self) -> None:
        from . import actions  # noqa: F401  (register the schedule-change executor)
