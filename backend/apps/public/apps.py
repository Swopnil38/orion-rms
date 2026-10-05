from django.apps import AppConfig


class PublicConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.public"
    label = "public"

    def ready(self) -> None:
        from . import handlers  # noqa: F401  (deposit settlement on reservation events)
