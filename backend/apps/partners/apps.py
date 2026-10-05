from django.apps import AppConfig


class PartnersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.partners"
    label = "partners"

    def ready(self) -> None:
        from . import handlers  # noqa: F401  (subscribes to menu and order events)
