"""Floor plans, tables and live seating, reservations and the waitlist (FOH-01..04)."""

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import ArrayField, DateTimeRangeField, RangeOperators
from django.db import models

from apps.core.models import LocationModel, TenantModel


class FloorPlan(LocationModel):
    name = models.CharField(max_length=80)
    sort_order = models.PositiveIntegerField(default=0)
    archived_at = models.DateTimeField(null=True, blank=True)


class Zone(models.TextChoices):
    INDOOR = "indoor", "Indoor"
    PATIO = "patio", "Patio"
    BAR = "bar", "Bar"


class Section(LocationModel):
    name = models.CharField(max_length=80)
    color_index = models.PositiveSmallIntegerField(default=0)
    archived_at = models.DateTimeField(null=True, blank=True)


class TableShape(models.TextChoices):
    ROUND = "round", "Round"
    SQUARE = "square", "Square"
    RECT = "rect", "Rectangle"
    BOOTH = "booth", "Booth"
    BAR = "bar", "Bar seat"


class Table(LocationModel):
    floor_plan = models.ForeignKey(FloorPlan, on_delete=models.CASCADE, related_name="tables")
    section = models.ForeignKey(
        Section, on_delete=models.SET_NULL, null=True, blank=True, related_name="tables"
    )
    name = models.CharField(max_length=16)
    shape = models.CharField(max_length=8, choices=TableShape.choices, default=TableShape.SQUARE)
    zone = models.CharField(max_length=8, choices=Zone.choices, default=Zone.INDOOR)
    seats_min = models.PositiveSmallIntegerField(default=1)
    seats_max = models.PositiveSmallIntegerField(default=4)
    # Position on the plan grid (design units), size and rotation in degrees.
    x = models.IntegerField(default=0)
    y = models.IntegerField(default=0)
    width = models.PositiveIntegerField(default=80)
    height = models.PositiveIntegerField(default=80)
    rotation = models.SmallIntegerField(default=0)
    combinable = models.BooleanField(default=True)
    reservable = models.BooleanField(default=True)
    needs_cleaning = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)


class SeatingStatus(models.TextChoices):
    """Live table states while a party is seated (FOH-02)."""

    SEATED = "seated", "Seated"
    ORDERED = "ordered", "Ordered"
    MAINS_OUT = "mains_out", "Mains out"
    CHECK_DROPPED = "check_dropped", "Check dropped"
    PAID = "paid", "Paid"
    CLOSED = "closed", "Closed"


class Seating(LocationModel):
    """A party at one or more (combined) tables, from seating until they leave."""

    tables = models.ManyToManyField(Table, related_name="seatings")
    covers = models.PositiveSmallIntegerField()
    guest = models.ForeignKey(
        "guests.Guest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    reservation = models.OneToOneField(
        "floor.Reservation",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="seating",
    )
    waitlist_entry = models.OneToOneField(
        "floor.WaitlistEntry",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="seating",
    )
    server = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    status = models.CharField(
        max_length=16, choices=SeatingStatus.choices, default=SeatingStatus.SEATED
    )
    seated_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)


class ReservationStatus(models.TextChoices):
    BOOKED = "booked", "Booked"
    CONFIRMED = "confirmed", "Confirmed"
    ARRIVED = "arrived", "Arrived"
    SEATED = "seated", "Seated"
    COMPLETED = "completed", "Completed"
    CANCELED = "canceled", "Canceled"
    NO_SHOW = "no_show", "No-show"


ACTIVE_RESERVATION = [
    ReservationStatus.BOOKED,
    ReservationStatus.CONFIRMED,
    ReservationStatus.ARRIVED,
    ReservationStatus.SEATED,
]


class Reservation(LocationModel):
    guest = models.ForeignKey("guests.Guest", on_delete=models.PROTECT, related_name="+")
    party_size = models.PositiveSmallIntegerField()
    starts_at = models.DateTimeField(db_index=True)
    duration_minutes = models.PositiveSmallIntegerField()
    status = models.CharField(
        max_length=16, choices=ReservationStatus.choices, default=ReservationStatus.BOOKED
    )
    notes = models.TextField(blank=True)
    occasion = models.CharField(max_length=40, blank=True)
    tags = ArrayField(models.CharField(max_length=40), default=list, blank=True)
    source = models.CharField(max_length=16, default="phone")  # phone | walk_in | online (R3)
    is_late = models.BooleanField(default=False)
    arrived_at = models.DateTimeField(null=True, blank=True)
    canceled_reason = models.CharField(max_length=200, blank=True)
    confirmation_sent_at = models.DateTimeField(null=True, blank=True)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)


class ReservationTable(TenantModel):
    """A table held for a reservation. The exclusion constraint makes double-booking a table for
    overlapping times impossible at the database level (FOH-03 AC)."""

    reservation = models.ForeignKey(Reservation, on_delete=models.CASCADE, related_name="holds")
    table = models.ForeignKey(Table, on_delete=models.PROTECT, related_name="+")
    period = DateTimeRangeField()
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            ExclusionConstraint(
                name="reservationtable_no_overlap",
                expressions=[("table", RangeOperators.EQUAL), ("period", RangeOperators.OVERLAPS)],
                condition=models.Q(active=True),
            )
        ]


class ReservationSettings(LocationModel):
    """Per-location reservation rules (FOH-03)."""

    max_covers_per_slot = models.PositiveSmallIntegerField(default=0)  # per 15 min; 0 = no limit
    # {"2": 90, "4": 105, "6": 120}: minutes for parties up to that size; larger use default.
    durations = models.JSONField(default=dict, blank=True)
    default_duration_minutes = models.PositiveSmallIntegerField(default=120)
    reminder_hours = models.PositiveSmallIntegerField(default=24)
    late_after_minutes = models.PositiveSmallIntegerField(default=15)
    upcoming_window_minutes = models.PositiveSmallIntegerField(default=60)  # "Reserved" state

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["location"], name="reservationsettings_unique")
        ]


class WaitlistStatus(models.TextChoices):
    WAITING = "waiting", "Waiting"
    NOTIFIED = "notified", "Notified"
    SEATED = "seated", "Seated"
    CANCELED = "canceled", "Canceled"
    LEFT = "left", "Left"


class WaitlistEntry(LocationModel):
    guest = models.ForeignKey(
        "guests.Guest", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20, blank=True)
    party_size = models.PositiveSmallIntegerField()
    quoted_minutes = models.PositiveSmallIntegerField()
    status = models.CharField(
        max_length=16, choices=WaitlistStatus.choices, default=WaitlistStatus.WAITING
    )
    notes = models.CharField(max_length=200, blank=True)
    notified_at = models.DateTimeField(null=True, blank=True)
    seated_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    cancel_source = models.CharField(max_length=16, blank=True)  # host | sms

    @property
    def actual_wait_minutes(self) -> int | None:
        if self.seated_at is None:
            return None
        return int((self.seated_at - self.created_at).total_seconds() // 60)
