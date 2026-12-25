import uuid
from collections import defaultdict

from celery import shared_task
from django.db import transaction

from bookings.live import publish_seats
from bookings.models import Booking, BookingSeat, Ticket
from bookings.services import expire
from common import clock


@shared_task
def issue_tickets(booking_id: int) -> None:
    """One ticket per active seat of a paid booking. Safe to run twice, also at the same time."""
    with transaction.atomic():
        booking = Booking.objects.select_for_update().get(pk=booking_id)
        if booking.status != Booking.Status.PAID:
            return
        Ticket.objects.bulk_create(
            [
                Ticket(booking_seat=seat, code=uuid.uuid4(), issued_at=clock.now())
                for seat in booking.seats.filter(active=True, ticket=None)
            ],
            ignore_conflicts=True,
        )


@shared_task
def issue_missing_tickets() -> None:
    """Safety net: finds paid bookings whose ticket job was lost, for example in a crash."""
    missing = BookingSeat.objects.filter(active=True, ticket=None, booking__status=Booking.Status.PAID)
    for booking_id in missing.values_list("booking_id", flat=True).distinct()[:500]:
        issue_tickets.delay(booking_id)


@shared_task
def expire_holds() -> None:
    """Housekeeping only. A hold past its time is already free for the next customer without this."""
    with transaction.atomic():
        overdue = (
            Booking.objects.select_for_update(skip_locked=True)
            .filter(status=Booking.Status.HELD, expires_at__lte=clock.now())
            .order_by("pk")[:500]
        )
        released = defaultdict(list)
        for booking in overdue:
            released[booking.event_id] += expire(booking)
        for event_id in sorted(released):  # one order for everybody who locks several events
            publish_seats(event_id, released[event_id])
