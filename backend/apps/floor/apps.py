from django.apps import AppConfig


class FloorConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.floor"
    label = "floor"

    def ready(self) -> None:
        from apps.core import realtime
        from apps.notifications import services as notifications

        from . import services

        realtime.register_topic("host", "floor.view")
        notifications.register_inbound_sms_handler(services.handle_waitlist_reply)
