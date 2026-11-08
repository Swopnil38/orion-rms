from django.apps import AppConfig


class PrintingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.printing"
    label = "printing"

    def ready(self) -> None:
        from . import handlers  # noqa: F401  (subscribes to kitchen events)
