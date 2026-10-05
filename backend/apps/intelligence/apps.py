from django.apps import AppConfig


class IntelligenceConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.intelligence"
    label = "intelligence"

    def ready(self) -> None:
        from apps.core import realtime

        from . import actions, handlers  # noqa: F401  (register executors and event handlers)
        from .pulse import executors  # noqa: F401  (pulse.winback_campaign executor)
        from .sage import actions as sage_actions  # noqa: F401  (sage.* executors)
        from .vanguard import schedule  # noqa: F401  (vanguard.draft_schedule executor)

        realtime.register_topic("alerts", "alerts.view")
