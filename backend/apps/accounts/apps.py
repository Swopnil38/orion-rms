from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = "apps.accounts"
    label = "accounts"

    def ready(self) -> None:
        from apps.core.access import register_device_resolver, register_resolver

        from . import schema  # noqa: F401  (registers the OpenAPI auth extension)
        from .access import resolve_device_access, resolve_location_access

        register_resolver(resolve_location_access)
        register_device_resolver(resolve_device_access)
