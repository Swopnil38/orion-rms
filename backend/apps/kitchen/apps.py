from django.apps import AppConfig


class KitchenConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.kitchen"
    label = "kitchen"

    def ready(self) -> None:
        from apps.core import realtime

        from . import handlers  # noqa: F401  (subscribes to order events)

        realtime.register_topic("kitchen", "kitchen.view")
