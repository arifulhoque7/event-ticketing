from datetime import datetime

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from catalog.models import Event, Seat, Section


class IllegalTransition(Exception):
    pass


class Booking(models.Model):
    class Status(models.TextChoices):
        HELD = "held"
        EXPIRED = "expired"
        PAID = "paid"
        CANCELLED = "cancelled"

    TRANSITIONS = {
        Status.HELD: {Status.PAID, Status.EXPIRED},
        Status.EXPIRED: {Status.PAID},  # late payment while the seats are still free
        Status.PAID: {Status.CANCELLED},
        Status.CANCELLED: set(),
    }

    customer = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="bookings")
    # booking_list starts with event, so the usual index on the foreign key would be a second copy.
    event = models.ForeignKey(Event, models.PROTECT, related_name="bookings", db_index=False)
    status = models.CharField(max_length=10, choices=Status, default=Status.HELD)
    idempotency_key = models.CharField(max_length=100)
    request_hash = models.CharField(max_length=64)
    coupon_code = models.CharField(max_length=40, blank=True)

    held_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    paid_at = models.DateTimeField(null=True)

    # The price is fixed when the hold is created.
    gross_poisha = models.PositiveBigIntegerField()
    early_bird_poisha = models.PositiveBigIntegerField()
    subtotal_poisha = models.PositiveBigIntegerField()
    discount_poisha = models.PositiveBigIntegerField()
    discount_code = models.CharField(max_length=20, blank=True)
    service_fee_poisha = models.PositiveBigIntegerField()
    vat_poisha = models.PositiveBigIntegerField()
    payable_poisha = models.PositiveBigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["customer", "idempotency_key"], name="booking_idempotency_unique"),
            models.CheckConstraint(
                condition=Q(status__in=["held", "expired", "paid", "cancelled"]), name="booking_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(status__in=["held", "expired"], paid_at__isnull=True)
                | Q(status__in=["paid", "cancelled"], paid_at__isnull=False),
                name="booking_paid_at_matches_status",
            ),
            models.CheckConstraint(
                condition=Q(subtotal_poisha=F("gross_poisha") - F("early_bird_poisha")),
                name="booking_subtotal_adds_up",
            ),
        ]
        indexes = [
            models.Index(fields=["expires_at"], condition=Q(status="held"), name="booking_open_holds"),
            # Reports: paid bookings of an event by payment time, answered from the index alone.
            models.Index(
                fields=["event", "paid_at"],
                include=["id", "status", "payable_poisha"],
                condition=Q(status__in=["paid", "cancelled"]),
                name="booking_sales",
            ),
            # Booking list: date range, order and paging in one index.
            models.Index(fields=["event", "held_at", "id"], name="booking_list"),
        ]

    def transition(self, to: str) -> None:
        """Change the status. The caller holds the lock on this booking and saves it."""
        if to not in self.TRANSITIONS[self.status]:
            raise IllegalTransition(f"booking {self.pk}: {self.status} -> {to}")
        self.status = to


class BookingSeat(models.Model):
    booking = models.ForeignKey(Booking, models.PROTECT, related_name="seats")
    seat = models.ForeignKey(Seat, models.PROTECT, related_name="booking_seats")
    # Copied from the seat's row, like the price: a report must not join every seat of the venue.
    section = models.ForeignKey(Section, models.PROTECT, related_name="+", db_index=False)
    # True while this booking occupies the seat. An expired hold may still say True until
    # somebody releases it, so readers also check the booking's expires_at.
    active = models.BooleanField(default=True)
    sold_at = models.DateTimeField(null=True)  # the booking's paid_at; empty while the seat is only held
    price_poisha = models.PositiveBigIntegerField()
    early_bird_poisha = models.PositiveBigIntegerField()
    net_poisha = models.PositiveBigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["seat"], condition=Q(active=True), name="seat_sold_once"),
            models.UniqueConstraint(fields=["booking", "seat"], name="booking_seat_unique"),
        ]
        indexes = [
            # Report: sold seats per section in a date range, counted from the index alone.
            models.Index(
                fields=["section", "sold_at"], condition=Q(active=True, sold_at__isnull=False), name="seat_sales"
            ),
        ]


def occupied(now: datetime) -> Q:
    """Filter for BookingSeat: really occupied at `now`, whatever the worker has cleaned up so far."""
    return Q(active=True) & (
        Q(booking__status=Booking.Status.PAID)
        | Q(booking__status=Booking.Status.HELD, booking__expires_at__gt=now)
    )


class Ticket(models.Model):
    # One-to-one is what makes the ticket job safe to run twice.
    booking_seat = models.OneToOneField(BookingSeat, models.PROTECT, related_name="ticket")
    code = models.UUIDField(unique=True)
    issued_at = models.DateTimeField()


class SeatRefund(models.Model):
    booking_seat = models.OneToOneField(BookingSeat, models.PROTECT, related_name="refund")
    rate_bps = models.PositiveIntegerField()
    amount_poisha = models.PositiveBigIntegerField()
    created_at = models.DateTimeField()
