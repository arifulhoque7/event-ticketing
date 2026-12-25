"""Organizer reports. All grouping happens in SQL; days are the event's own calendar days."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db.models import Count, Q, QuerySet, Sum
from django.db.models.functions import TruncDate

from bookings.models import Booking, BookingSeat, SeatRefund
from catalog.models import Event

SOLD = [Booking.Status.PAID, Booking.Status.CANCELLED]  # money came in; refunds are reported separately


def day_range(event: Event, first: date, last: date) -> tuple[datetime, datetime]:
    """Midnight to midnight in the event's time zone. The end is not included."""
    zone = ZoneInfo(event.timezone)
    return (
        datetime.combine(first, time.min, zone),
        datetime.combine(last + timedelta(days=1), time.min, zone),
    )


def sales_per_day(event: Event, first: date, last: date) -> list[dict]:
    start, end = day_range(event, first, last)
    rows = (
        Booking.objects.filter(event=event, status__in=SOLD, paid_at__gte=start, paid_at__lt=end)
        .annotate(day=TruncDate("paid_at", tzinfo=ZoneInfo(event.timezone)))
        .values("day")
        .annotate(revenue=Sum("payable_poisha"), bookings=Count("pk"))
        .order_by()
    )
    found = {row["day"]: row for row in rows}
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    return [
        {
            "date": day.isoformat(),
            "revenue_poisha": found[day]["revenue"] if day in found else 0,
            "bookings": found[day]["bookings"] if day in found else 0,
        }
        for day in days
    ]


def sales_per_section(event: Event, first: date, last: date) -> list[dict]:
    start, end = day_range(event, first, last)
    sold = dict(
        BookingSeat.objects.filter(
            active=True,
            booking__event=event,
            booking__status=Booking.Status.PAID,
            booking__paid_at__gte=start,
            booking__paid_at__lt=end,
        )
        .values("seat__row__section")
        .annotate(sold=Count("pk"))
        .values_list("seat__row__section", "sold")
    )
    return [
        {
            "name": section.name,
            "seats": section.seat_count,
            "sold": sold.get(section.pk, 0),
            "occupancy_percent": f"{100 * sold.get(section.pk, 0) / section.seat_count:.2f}",
        }
        for section in event.sections.annotate(seat_count=Count("rows__seats")).filter(seat_count__gt=0)
    ]


def refunds_paid(event: Event, first: date, last: date) -> int:
    start, end = day_range(event, first, last)
    return (
        SeatRefund.objects.filter(
            booking_seat__booking__event=event, created_at__gte=start, created_at__lt=end
        ).aggregate(total=Sum("amount_poisha"))["total"]
        or 0
    )


def booking_page(
    event: Event, first: date, last: date, *, email: str, status: str, before: int | None, size: int
) -> QuerySet[Booking]:
    """Newest first. `before` is the last id of the previous page: no OFFSET, so page 5,000 costs the same as page 1."""
    start, end = day_range(event, first, last)
    where = Q(event=event, held_at__gte=start, held_at__lt=end)
    if email:
        where &= Q(customer__email__icontains=email)
    if status:
        where &= Q(status=status)
    if before:
        where &= Q(pk__lt=before)
    return (
        Booking.objects.filter(where)
        .select_related("customer")
        .prefetch_related("seats__seat__row")
        .order_by("-pk")[:size]
    )
