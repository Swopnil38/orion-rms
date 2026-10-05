"""Kitchen stations and tickets (KDS-01..05)."""

from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.models import LocationModel, TenantModel


class Station(LocationModel):
    """A KDS screen. ``routes`` are the item station keys it shows; expo sees whole tickets."""

    name = models.CharField(max_length=40)
    routes = ArrayField(models.CharField(max_length=16), default=list, blank=True)
    is_expo = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)
    # Ticket aging thresholds in seconds (KDS-03): green → amber → orange → red.
    amber_after = models.PositiveIntegerField(default=300)
    orange_after = models.PositiveIntegerField(default=600)
    red_after = models.PositiveIntegerField(default=900)
    is_active = models.BooleanField(default=True)


class TicketStatus(models.TextChoices):
    NEW = "new", "New"
    IN_PROGRESS = "in_progress", "In progress"
    DONE = "done", "Done"


class Ticket(LocationModel):
    """Items from one send for one station."""

    station = models.ForeignKey(Station, on_delete=models.PROTECT, related_name="tickets")
    batch_id = models.UUIDField(db_index=True)  # the send (OrderItemsSent event)
    check_ref = models.ForeignKey(
        "orders.Check", on_delete=models.CASCADE, related_name="+", db_column="check_id"
    )
    check_number = models.PositiveIntegerField()
    mode = models.CharField(max_length=8)
    table_label = models.CharField(max_length=60, blank=True)
    server_name = models.CharField(max_length=60, blank=True)
    status = models.CharField(max_length=12, choices=TicketStatus.choices, default=TicketStatus.NEW)
    fired_at = models.DateTimeField(db_index=True)
    started_at = models.DateTimeField(null=True, blank=True)
    done_at = models.DateTimeField(null=True, blank=True)
    recalled_at = models.DateTimeField(null=True, blank=True)
    # Counter orders (J-02): the customer picked the order up, so expo stops calling the number.
    collected_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["batch_id", "station"], name="ticket_unique_per_send")
        ]


class TicketItemStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    DONE = "done", "Done"
    VOIDED = "voided", "Voided"


class TicketItem(TenantModel):
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="items")
    order_item = models.ForeignKey("orders.OrderItem", on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=120)
    quantity = models.PositiveIntegerField()
    seat = models.PositiveSmallIntegerField(default=0)
    course = models.CharField(max_length=16)
    modifiers = models.JSONField(default=list, blank=True)  # names, children indented
    notes = models.CharField(max_length=200, blank=True)
    allergy = models.CharField(max_length=200, blank=True)
    status = models.CharField(
        max_length=8, choices=TicketItemStatus.choices, default=TicketItemStatus.PENDING
    )
    allergy_acknowledged_at = models.DateTimeField(null=True, blank=True)
    allergy_acknowledged_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    done_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["ticket", "order_item"], name="ticketitem_unique_per_ticket"
            )
        ]
