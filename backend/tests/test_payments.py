"""TC-16 to TC-19 and the other webhook rules of Part C."""

import json
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.db import IntegrityError, transaction

from bookings.models import Booking, BookingSeat, IllegalTransition, Ticket
from bookings.tasks import expire_holds, issue_missing_tickets, issue_tickets
from common import clock
from payments.models import Payment, WebhookEvent
from payments.signature import sign
from tests.conftest import (
    BEFORE_NEW_YEAR, SECRET, event_body, hold, in_parallel, pay, send_webhook, start_payment,
)

# Commits are real here, so the ticket job that runs after the commit really runs.
pytestmark = pytest.mark.django_db(transaction=True)

SEATS = ["C-1", "C-2"]


@pytest.fixture
def held(event, customer) -> tuple[dict, str, int]:
    booking = hold(customer, event, SEATS).json()
    return booking, start_payment(customer, booking["id"]), booking["price"]["payable_poisha"] // 100


def status(booking) -> str:
    return Booking.objects.get(pk=booking["id"]).status


def test_signature_of_the_example_in_the_brief():
    body = b'{"event_id":"evt_1001","type":"payment.succeeded","payment_ref":"PAY-1001","amount":7220}'
    expected = "80b3d49b457bfe360e0575fcdb493bc3e406db312494266eddb9018c71d6d7d4"
    assert sign(SECRET, 1798700000, body) == expected


def test_success_pays_the_booking_and_issues_one_ticket_per_seat(held):
    booking, ref, amount = held
    assert not BookingSeat.objects.filter(sold_at__isnull=False).exists()
    assert send_webhook(event_body(ref, amount)).status_code == 200
    assert status(booking) == "paid"
    assert Ticket.objects.count() == 2
    assert set(BookingSeat.objects.values_list("sold_at", flat=True)) == {Booking.objects.get().paid_at}


def test_tc16_same_event_three_times_in_parallel(held):
    booking, ref, amount = held
    responses = in_parallel(*[lambda: send_webhook(event_body(ref, amount))] * 3)
    assert [r.status_code for r in responses] == [200] * 3
    assert status(booking) == "paid"
    assert Ticket.objects.count() == 2
    assert sorted(WebhookEvent.objects.values_list("outcome", flat=True)) == ["applied", "ignored", "ignored"]


def test_tc17_failed_after_succeeded_changes_nothing(held):
    booking, ref, amount = held
    send_webhook(event_body(ref, amount))
    assert send_webhook(event_body(ref, amount, "payment.failed", "evt_2")).status_code == 200
    assert status(booking) == "paid"
    assert Payment.objects.get().status == "succeeded"


def test_succeeded_after_failed_pays_the_booking(held):
    booking, ref, amount = held
    send_webhook(event_body(ref, amount, "payment.failed"))
    assert status(booking) == "held"
    send_webhook(event_body(ref, amount, event_id="evt_2"))
    assert status(booking) == "paid"


def test_customer_can_try_again_after_a_failure(held, customer):
    booking, ref, amount = held
    send_webhook(event_body(ref, amount, "payment.failed"))
    second = start_payment(customer, booking["id"])
    assert second != ref
    send_webhook(event_body(second, amount, event_id="evt_2"))
    # The first payment succeeds after all: the customer has now paid twice.
    send_webhook(event_body(ref, amount, event_id="evt_3"))
    assert status(booking) == "paid"
    assert Payment.objects.get(ref=ref).status == "refund_due"
    assert Payment.objects.get(ref=second).status == "succeeded"


@pytest.mark.parametrize("worker_ran", [False, True])
def test_tc18_late_payment_when_the_seats_were_sold(event, new_customer, worker_ran):
    late, winner = new_customer(), new_customer()
    with clock.frozen(BEFORE_NEW_YEAR):
        booking = hold(late, event, SEATS).json()
        ref = start_payment(late, booking["id"])
    with clock.frozen(BEFORE_NEW_YEAR + timedelta(minutes=9)):
        if worker_ran:
            expire_holds()
        winner_booking = hold(winner, event, SEATS).json()
        pay(winner, winner_booking)
        response = send_webhook(event_body(ref, booking["price"]["payable_poisha"] // 100, event_id="evt_late"))
    assert response.status_code == 200
    assert status(winner_booking) == "paid"
    assert status(booking) == "expired"
    payment = Payment.objects.get(ref=ref)
    assert payment.status == "refund_due"
    assert "another booking" in payment.problem
    assert set(BookingSeat.objects.filter(active=True).values_list("booking", flat=True)) == {winner_booking["id"]}
    assert WebhookEvent.objects.get(event_id="evt_late").outcome == "refund_due"


@pytest.mark.parametrize("worker_ran", [False, True])
def test_d3_late_payment_when_the_seats_are_still_free(event, customer, worker_ran):
    with clock.frozen(BEFORE_NEW_YEAR):
        booking = hold(customer, event, SEATS).json()
        ref = start_payment(customer, booking["id"])
    with clock.frozen(BEFORE_NEW_YEAR + timedelta(minutes=9)):
        if worker_ran:
            expire_holds()
            assert status(booking) == "expired"
        send_webhook(event_body(ref, booking["price"]["payable_poisha"] // 100))
    assert status(booking) == "paid"
    assert Ticket.objects.count() == 2


def test_late_payment_and_a_new_hold_at_the_same_moment(event, new_customer):
    for i in range(10):
        late, other = new_customer(), new_customer()
        seats = [f"{'CDEFGHJKLM'[i]}-{n}" for n in (1, 2)]
        with clock.frozen(BEFORE_NEW_YEAR):
            booking = hold(late, event, seats).json()
            ref = start_payment(late, booking["id"])
        body = event_body(ref, booking["price"]["payable_poisha"] // 100)
        with clock.frozen(BEFORE_NEW_YEAR + timedelta(minutes=9)):
            webhook, new_hold = in_parallel(lambda: send_webhook(body), lambda: hold(other, event, seats))
        assert webhook.status_code == 200
        outcome = (status(booking), new_hold.status_code, Payment.objects.get(ref=ref).status)
        assert outcome in {("paid", 409, "succeeded"), ("expired", 201, "refund_due")}


@pytest.mark.parametrize("problem", ["body", "old", "future", "missing"])
def test_tc19_bad_signature_or_timestamp_changes_nothing(held, problem):
    booking, ref, amount = held
    body, now = event_body(ref, amount), int(clock.now().timestamp())
    if problem == "body":
        response = send_webhook(body.replace(b"evt_1", b"evt_2"), signature=sign(SECRET, now, body), signed_at=now)
    elif problem == "missing":
        response = send_webhook(body, signature="x")
    else:
        response = send_webhook(body, signed_at=now + (360 if problem == "future" else -360))
    assert response.status_code == 401
    assert status(booking) == "held"
    assert Payment.objects.get().status == "pending"
    assert not WebhookEvent.objects.exists()


def test_wrong_amount_does_not_confirm_and_the_organizer_sees_why(held, event, client):
    booking, ref, amount = held
    assert send_webhook(event_body(ref, amount - 1)).status_code == 200
    assert status(booking) == "held"
    assert not Ticket.objects.exists()
    client.force_login(event.organizer)
    [problem] = client.get(f"/organizer/events/{event.pk}/payment-problems").json()["problems"]
    assert problem["status"] == "amount_mismatch"
    assert str(amount - 1) in problem["problem"] and str(amount) in problem["problem"]


def test_c3_crash_after_commit_is_repaired_by_the_retry(held):
    booking, ref, amount = held
    with patch("payments.services.issue_tickets.delay", side_effect=ConnectionError("Redis is down")):
        send_webhook(event_body(ref, amount))
    assert status(booking) == "paid"
    assert not Ticket.objects.exists()
    send_webhook(event_body(ref, amount))
    assert Ticket.objects.count() == 2


def test_c3_sweeper_issues_tickets_when_no_retry_comes(held):
    _, ref, amount = held
    with patch("payments.services.issue_tickets.delay"):
        send_webhook(event_body(ref, amount))
    assert not Ticket.objects.exists()
    issue_missing_tickets()
    assert Ticket.objects.count() == 2


def test_ticket_job_runs_twice_at_the_same_time(held):
    booking, ref, amount = held
    with patch("payments.services.issue_tickets.delay"):
        send_webhook(event_body(ref, amount))
    in_parallel(*[lambda: issue_tickets(booking["id"])] * 4)
    assert Ticket.objects.count() == 2


def test_unknown_and_unreadable_events_are_kept(db):
    assert send_webhook(event_body("PAY-nobody", 1)).status_code == 200
    for body in (b"not json", b"[]", json.dumps({"event_id": "e", "type": "t", "payment_ref": "p", "amount": True}).encode()):
        assert send_webhook(body).status_code == 400
    assert list(WebhookEvent.objects.order_by("pk").values_list("outcome", flat=True)) == ["unknown_payment"] + ["invalid"] * 3


def test_expired_hold_cannot_start_a_payment(event, customer):
    with clock.frozen(BEFORE_NEW_YEAR):
        booking = hold(customer, event, SEATS).json()
    with clock.frozen(BEFORE_NEW_YEAR + timedelta(minutes=8)):
        assert customer.post(f"/bookings/{booking['id']}/payments").status_code == 409


def test_d4_illegal_transitions_are_refused(held):
    booking = Booking.objects.get()
    with pytest.raises(IllegalTransition):
        booking.transition("cancelled")
    with pytest.raises(IntegrityError), transaction.atomic():
        Booking.objects.update(status="paid")  # going around the code: the database refuses too


def test_database_refuses_a_second_active_seat(held, event):
    seat = BookingSeat.objects.select_related("booking").first()
    other = Booking.objects.get()
    other.pk, other.idempotency_key = None, "other"
    other.save()
    with pytest.raises(IntegrityError, match="seat_sold_once"), transaction.atomic():
        BookingSeat.objects.create(
            booking=other, seat=seat.seat, section=seat.section, price_poisha=0, early_bird_poisha=0, net_poisha=0
        )
