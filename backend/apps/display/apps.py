from django.apps import AppConfig


class DisplayConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.display"
    label = "display"

    def ready(self) -> None:
        from apps.core import realtime

        from . import handlers  # noqa: F401  (subscribes to order events)

        realtime.register_topic("display", "display.view")
