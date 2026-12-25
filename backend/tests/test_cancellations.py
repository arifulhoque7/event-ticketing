"""TC-13 through the API, and what happens to the seats afterwards."""

import pytest

from bookings.models import SeatRefund
from tests.conftest import BEFORE_NEW_YEAR, dhaka, hold, in_parallel, pay
from common import clock

pytestmark = pytest.mark.django_db(transaction=True)
X = ["C-1", "C-2", "G-1", "G-2", "G-3"]


@pytest.fixture
def paid(event, customer) -> dict:
    with clock.frozen(BEFORE_NEW_YEAR):
        booking = hold(customer, event, X, "STAGE15").json()
        assert booking["price"]["payable_poisha"] == 722_000
        pay(customer, booking)
    return booking


def cancel(client, booking, seats):
    return client.post(f"/bookings/{booking['id']}/cancel", {"seats": seats}, format="json")


@pytest.mark.parametrize(
    ("at", "total"), [("2027-01-12 19:00:00", 256_315), ("2027-01-12 19:00:01", 142_398)]
)
def test_tc13_refund_and_seats_back_on_sale(event, customer, new_customer, paid, at, total):
    with clock.frozen(dhaka(at)):
        response = cancel(customer, paid, ["C-1", "G-3"])
        assert response.status_code == 200
        assert response.json()["refunded_poisha"] == total
        assert response.json()["status"] == "paid"
        assert hold(new_customer(), event, ["C-1"]).status_code == 201


def test_cancelling_every_seat_cancels_the_booking(customer, paid):
    with clock.frozen(dhaka("2027-01-02 12:00:00")):
        assert cancel(customer, paid, X).json()["status"] == "cancelled"
        assert cancel(customer, paid, X).status_code == 409


def test_double_click_on_cancel_refunds_once(customer, paid):
    with clock.frozen(dhaka("2027-01-02 12:00:00")):
        responses = in_parallel(*[lambda: cancel(customer, paid, ["C-1"])] * 2)
    assert sorted(r.status_code for r in responses) == [200, 409]
    assert SeatRefund.objects.count() == 1


def test_an_unpaid_hold_cannot_be_cancelled_for_money(event, customer):
    booking = hold(customer, event, ["D-1", "D-2"]).json()
    assert cancel(customer, booking, ["D-1"]).status_code == 409
    assert not SeatRefund.objects.exists()
