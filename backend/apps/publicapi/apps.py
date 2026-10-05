from django.apps import AppConfig


class PublicApiConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.publicapi"
    label = "publicapi"

    def ready(self) -> None:
        from . import subscribers  # noqa: F401  (domain events become webhook deliveries)
