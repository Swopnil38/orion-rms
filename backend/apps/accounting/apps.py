from django.apps import AppConfig


class AccountingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounting"
    label = "accounting"

    def ready(self) -> None:
        from . import handlers  # noqa: F401  (finance events become ledger entries)
