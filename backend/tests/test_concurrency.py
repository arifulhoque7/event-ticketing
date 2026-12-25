"""TC-05, TC-06, TC-07, TC-15: real threads, real PostgreSQL connections, real commits."""

import pytest

from bookings.models import Booking, BookingSeat
from tests.conftest import hold, in_parallel

pytestmark = pytest.mark.django_db(transaction=True)


def active_seats() -> set[str]:
    return set(BookingSeat.objects.filter(active=True).values_list("seat__label", flat=True))


def test_tc05_fifty_customers_want_the_same_two_seats(event, new_customer):
    clients = [new_customer() for _ in range(50)]
    responses = in_parallel(*[lambda c=c: hold(c, event, ["C-1", "C-2"]) for c in clients])
    assert sorted(r.status_code for r in responses) == [201] + [409] * 49
    assert all(r.json()["taken"] == ["C-1", "C-2"] for r in responses if r.status_code == 409)
    assert Booking.objects.count() == 1


def test_tc06_two_valid_holds_must_not_leave_a_seat_alone_together(event, new_customer):
    a, b = new_customer(), new_customer()
    for _ in range(20):
        responses = in_parallel(
            lambda: hold(a, event, ["E-1", "E-2"]), lambda: hold(b, event, ["E-4", "E-5"])
        )
        assert sorted(r.status_code for r in responses) == [201, 422]
        assert active_seats() in ({"E-1", "E-2"}, {"E-4", "E-5"})
        clear_bookings()


def test_tc07_same_seats_in_opposite_order_never_deadlock(event, new_customer):
    a, b = new_customer(), new_customer()
    for _ in range(20):
        responses = in_parallel(
            lambda: hold(a, event, ["C-1", "C-2", "C-3"]), lambda: hold(b, event, ["C-3", "C-2", "C-1"])
        )
        assert sorted(r.status_code for r in responses) == [201, 409]
        clear_bookings()


def test_rows_in_opposite_order_never_deadlock(event, new_customer):
    a, b = new_customer(), new_customer()
    for _ in range(20):
        responses = in_parallel(
            lambda: hold(a, event, ["C-1", "C-2", "G-1", "G-2"]),
            lambda: hold(b, event, ["G-1", "G-2", "C-1", "C-2"]),
        )
        assert sorted(r.status_code for r in responses) == [201, 409]
        clear_bookings()


def test_tc15_double_click_gives_one_hold(event, customer):
    responses = in_parallel(*[lambda: hold(customer, event, ["C-1", "C-2"], key="click")] * 2)
    assert [r.status_code for r in responses] == [201, 201]
    assert responses[0].json() == responses[1].json()
    assert Booking.objects.count() == 1


def test_same_key_for_different_rows_at_the_same_moment(event, customer):
    for i in range(10):
        responses = in_parallel(
            lambda: hold(customer, event, ["C-1", "C-2"], key=f"k{i}"),
            lambda: hold(customer, event, ["G-1", "G-2"], key=f"k{i}"),
        )
        assert sorted(r.status_code for r in responses) == [201, 422]
        clear_bookings()


def clear_bookings():
    BookingSeat.objects.all().delete()
    Booking.objects.all().delete()
