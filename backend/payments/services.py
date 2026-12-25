import json
import logging
import secrets

from django.db import transaction

from bookings.live import publish_seats
from bookings.models import Booking, BookingSeat, occupied
from bookings.services import lock_rows, release_expired_holds
from bookings.tasks import issue_tickets
from common import clock
from gateway.services import create_charge
from payments.models import Payment, WebhookEvent

log = logging.getLogger(__name__)
Outcome = WebhookEvent.Outcome


class PaymentRejected(Exception):
    pass


@transaction.atomic
def start_payment(booking: Booking) -> Payment:
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    now = clock.now()
    if booking.status != Booking.Status.HELD or booking.expires_at <= now:
        raise PaymentRejected("The time to pay for these seats is over.")
    if booking.payments.filter(status=Payment.Status.AMOUNT_MISMATCH).exists():
        raise PaymentRejected("A payment for this booking is being checked by the organizer.")
    if pending := booking.payments.filter(status=Payment.Status.PENDING).first():
        return pending
    payment = Payment.objects.create(
        booking=booking,
        ref=f"PAY-{secrets.token_hex(12)}",
        amount_bdt=booking.payable_poisha // 100,
        created_at=now,
    )
    create_charge(payment.ref, payment.amount_bdt, return_url=f"/checkout/{booking.pk}")
    return payment


@transaction.atomic
def receive_event(raw_body: bytes) -> str:
    """Apply one correctly signed webhook. Repeats, delays and wrong order all end in the same state."""
    event = _parse(raw_body)
    payment = Payment.objects.filter(ref=event["payment_ref"]).first() if event else None
    if event is None:
        outcome = Outcome.INVALID
    elif payment is None:
        outcome = Outcome.UNKNOWN_PAYMENT
    else:
        outcome = _apply(payment, event)
    WebhookEvent.objects.create(
        event_id=event["event_id"] if event else "",
        payment=payment,
        raw_body=raw_body,
        outcome=outcome,
        received_at=clock.now(),
    )
    log.info("webhook %s: %s", event["event_id"] if event else "(unreadable)", outcome)
    return outcome


def _parse(raw_body: bytes) -> dict | None:
    try:
        event = json.loads(raw_body)
    except ValueError:
        return None
    if not isinstance(event, dict):
        return None
    texts = [event.get(name) for name in ("event_id", "type", "payment_ref")]
    if not all(isinstance(text, str) and 0 < len(text) <= 100 and "\x00" not in text for text in texts):
        return None
    if type(event.get("amount")) is not int:  # bool is a subclass of int, so isinstance is too wide
        return None
    return event


def _apply(payment: Payment, event: dict) -> str:
    lock_rows(payment.booking.seats.values_list("seat__row_id", flat=True))
    booking = Booking.objects.select_for_update().get(pk=payment.booking_id)
    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    now = clock.now()

    if event["type"] == "payment.failed":
        if not payment.can_become(Payment.Status.FAILED):
            return Outcome.IGNORED
        payment.transition(Payment.Status.FAILED)
        return Outcome.APPLIED
    if event["type"] != "payment.succeeded":
        return Outcome.IGNORED

    if payment.status == Payment.Status.SUCCEEDED:
        # A repeat. We may have crashed before queueing the tickets, so queue them again.
        _queue_tickets(booking)
        return Outcome.IGNORED
    if payment.status == Payment.Status.REFUND_DUE:
        return Outcome.IGNORED

    if event["amount"] != payment.amount_bdt:
        if payment.can_become(Payment.Status.AMOUNT_MISMATCH):
            payment.transition(
                Payment.Status.AMOUNT_MISMATCH,
                f"The gateway reported {event['amount']} BDT, but {payment.amount_bdt} BDT is payable.",
            )
        return Outcome.AMOUNT_MISMATCH

    problem, released = _claim_seats(booking, now)
    if problem:
        payment.transition(Payment.Status.REFUND_DUE, problem)
        if released:
            publish_seats(booking.event_id, released)
        return Outcome.REFUND_DUE
    payment.transition(Payment.Status.SUCCEEDED)
    booking.transition(Booking.Status.PAID)
    booking.paid_at = now
    booking.save(update_fields=["status", "paid_at"])
    booking.seats.update(sold_at=now)
    publish_seats(booking.event_id, {*booking.seats.values_list("seat_id", flat=True), *released})
    _queue_tickets(booking)
    return Outcome.APPLIED


def _claim_seats(booking: Booking, now) -> tuple[str, list[int]]:
    """Make sure the seats belong to this booking.

    Returns the reason when that is not possible, and the seats of other expired holds freed on the way.
    """
    if booking.status not in (Booking.Status.HELD, Booking.Status.EXPIRED):
        return f"The booking was already {booking.status} when this payment arrived.", []
    if booking.status == Booking.Status.HELD:
        return "", []  # still ours: nobody has released the seats, even if the time is over

    seat_ids = list(booking.seats.values_list("seat_id", flat=True))
    released = release_expired_holds(seat_ids, now)
    if BookingSeat.objects.filter(occupied(now), seat__in=seat_ids).exists():
        return "The payment arrived after the hold expired, and the seats belong to another booking.", released
    booking.seats.update(active=True)
    return "", released


def _queue_tickets(booking: Booking) -> None:
    # robust: if Redis is down, the payment still counts and the sweeper issues the tickets later
    transaction.on_commit(lambda: issue_tickets.delay(booking.pk), robust=True)
