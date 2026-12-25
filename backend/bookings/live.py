"""Tells every open seat map what changed."""

from collections.abc import Iterable

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction
from django.db.models import F

from bookings.models import Booking, BookingSeat, occupied
from catalog.models import Event, Seat
from common import clock


def group_name(event_id: int) -> str:
    return f"event.{event_id}"


def seat_states(seat_filter: dict) -> dict[int, dict]:
    """State of the occupied seats, by seat id. A seat that is missing here is free."""
    rows = BookingSeat.objects.filter(occupied(clock.now()), **seat_filter)
    return {
        seat_id: {"state": "sold"}
        if status == Booking.Status.PAID
        else {"state": "held", "until": expires_at.isoformat()}
        for seat_id, status, expires_at in rows.values_list("seat_id", "booking__status", "booking__expires_at")
    }


def publish_seats(event_id: int, seat_ids: Iterable[int]) -> None:
    """Call this last in the transaction that changed the seats.

    The update locks the event row until the commit, so versions follow the order of the commits.
    """
    seat_ids = list(seat_ids)
    Event.objects.filter(pk=event_id).update(seat_version=F("seat_version") + 1)
    version = Event.objects.values_list("seat_version", flat=True).get(pk=event_id)
    states = seat_states({"seat__in": seat_ids})
    message = {
        "type": "seats.changed",
        "version": version,
        "seats": [
            {"label": label, **states.get(seat_id, {"state": "free"})}
            for seat_id, label in Seat.objects.filter(pk__in=seat_ids).values_list("pk", "label")
        ],
    }
    send = async_to_sync(get_channel_layer().group_send)
    # robust: a lost message must not fail the request. The next version number reveals the gap.
    transaction.on_commit(lambda: send(group_name(event_id), message), robust=True)
