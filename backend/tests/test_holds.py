"""TC-01 to TC-04, TC-14, TC-15 and the other rules of Part A, through the API."""

from datetime import timedelta

import pytest

from bookings.models import Booking
from catalog import venue
from common import clock
from tests.conftest import BEFORE_NEW_YEAR, VENUE, hold, sell

pytestmark = pytest.mark.django_db


def rules(response) -> dict:
    return {v["rule"]: v["seats"] for v in response.json()["violations"]}


def test_tc01_at_most_six_seats(event, customer):
    response = hold(customer, event, [f"A-{n}" for n in range(1, 8)])
    assert response.status_code == 422
    assert "at most 6" in response.json()["violations"][0]["message"]
    assert "MAX_SEATS" in rules(response)
    assert not Booking.objects.exists()


def test_tc02_selection_must_not_leave_a_lonely_seat(event, customer):
    sell(event, ["C-1", "C-2", "C-3", "C-4"])
    blocked = hold(customer, event, ["C-6", "C-7"])
    assert blocked.status_code == 422
    assert rules(blocked) == {"LONELY_SEAT": ["C-5"]}
    assert hold(customer, event, ["C-5", "C-6"]).status_code == 201


def test_tc03_every_lonely_seat_is_listed(event, customer):
    response = hold(customer, event, ["D-2", "D-3", "D-5"])
    assert response.status_code == 422
    assert rules(response) == {"LONELY_SEAT": ["D-1", "D-4"]}


def test_tc04_a_seat_that_was_already_alone_can_be_booked(event, customer):
    sell(event, ["F-1", "F-3"])
    assert hold(customer, event, ["F-2"]).status_code == 201


GOLD = [f"{row}-{n}" for row in "CDEF" for n in range(1, 13)]


def sell_gold_except(event, *free):
    sell(event, [seat for seat in GOLD if seat not in free])


def test_d2_the_last_pair_of_a_section_can_be_split(event, customer):
    sell_gold_except(event, "C-11", "C-12")  # VIP and SILVER are still empty: another price is no alternative
    assert hold(customer, event, ["C-11"]).status_code == 201


def test_d2_two_last_pairs_can_be_split_too(event, customer):
    sell_gold_except(event, "C-11", "C-12", "F-1", "F-2")
    assert hold(customer, event, ["F-1"]).status_code == 201


@pytest.mark.parametrize("other", [["E-7"], ["E-1", "E-2", "E-3"]])
def test_d2_a_pair_stays_together_while_the_section_has_another_single_seat(event, customer, other):
    sell_gold_except(event, "C-11", "C-12", *other)
    refused = hold(customer, event, ["C-11"])
    assert refused.status_code == 422
    assert rules(refused) == {"LONELY_SEAT": ["C-12"]}
    assert f"for example {other[0]}." in refused.json()["violations"][0]["message"]
    assert hold(customer, event, [other[0]]).status_code == 201


def test_d2_the_whole_pair_can_always_be_booked(event, customer):
    sell_gold_except(event, "C-11", "C-12", "E-7")
    assert hold(customer, event, ["C-11", "C-12"]).status_code == 201


def test_d2_one_person_can_always_buy_until_the_section_is_full(event, customer):
    """The rule may refuse a seat, but it never leaves a single customer without any seat."""
    event.max_seats_per_booking = 1
    event.save()
    url = f"/events/{event.pk}/best-seats?count=1&section={event.sections.get(name='GOLD').pk}"
    for _ in GOLD:
        [seat] = customer.get(url).json()["seats"]
        assert hold(customer, event, [seat]).status_code == 201, seat
    assert customer.get(url).json() == {"seats": []}


def test_d2_can_be_switched_off_per_event(event, customer):
    event.allow_pair_split = False
    event.save()
    sell_gold_except(event, "C-11", "C-12")
    assert rules(hold(customer, event, ["C-11"])) == {"LONELY_SEAT": ["C-12"]}


def test_all_violations_come_back_together(event, customer):
    sell(event, ["B-1", "B-2"])
    response = hold(customer, event, ["B-2", "B-4", "C-1", "C-2", "C-3", "C-4", "C-5", "Q-1"])
    assert response.status_code == 409
    assert response.json()["taken"] == ["B-2"]
    assert rules(response).keys() == {"UNKNOWN_SEAT", "MAX_SEATS", "SEAT_TAKEN", "LONELY_SEAT"}
    assert rules(response)["LONELY_SEAT"] == ["B-3"]


def test_tc14_expired_hold_is_free_at_once_without_a_worker(event, new_customer):
    first, second = new_customer(), new_customer()
    with clock.frozen(BEFORE_NEW_YEAR):
        booking = hold(first, event, ["C-1", "C-2"]).json()
    with clock.frozen(BEFORE_NEW_YEAR + timedelta(minutes=7, seconds=59)):
        assert hold(second, event, ["C-1", "C-2"]).status_code == 409
    with clock.frozen(BEFORE_NEW_YEAR + timedelta(minutes=8)):
        assert hold(second, event, ["C-1", "C-2"]).status_code == 201
    assert Booking.objects.get(pk=booking["id"]).status == "expired"


def test_expired_neighbour_does_not_count_as_taken(event, new_customer):
    with clock.frozen(BEFORE_NEW_YEAR):
        hold(new_customer(), event, ["E-1", "E-2"])
    with clock.frozen(BEFORE_NEW_YEAR + timedelta(minutes=8)):
        # E-1 to E-3 are free again, so nothing is left alone
        assert hold(new_customer(), event, ["E-4", "E-5"]).status_code == 201


def test_same_idempotency_key_returns_the_same_hold(event, customer):
    first, second = (hold(customer, event, ["C-1", "C-2"], key="k") for _ in range(2))
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert Booking.objects.count() == 1


def test_idempotency_key_cannot_be_reused_for_other_seats(event, customer):
    hold(customer, event, ["C-1", "C-2"], key="k")
    assert hold(customer, event, ["D-1", "D-2"], key="k").status_code == 422
    assert Booking.objects.count() == 1


def test_idempotency_keys_of_two_customers_do_not_clash(event, new_customer):
    assert hold(new_customer(), event, ["C-1", "C-2"], key="k").status_code == 201
    assert hold(new_customer(), event, ["D-1", "D-2"], key="k").status_code == 201


def test_a_different_venue_works_without_code_changes(event, customer):
    other = venue.load_venue(
        {
            **VENUE,
            "name": "Small club",
            "hold_minutes": 3,
            "max_seats_per_booking": 2,
            "sections": [{"name": "FLOOR", "price_bdt": 999, "rows": ["R1"], "seats_per_row": 5}],
            "promotions": [],
        }
    )
    assert "at most 2" in hold(customer, other, ["R1-1", "R1-2", "R1-3"]).json()["violations"][0]["message"]
    booking = hold(customer, other, ["R1-1", "R1-2"])
    assert booking.status_code == 201
    assert booking.json()["price"]["gross_poisha"] == 199_800
    saved = Booking.objects.get()
    assert saved.expires_at - saved.held_at == timedelta(minutes=3)


def test_hold_after_the_event_started_is_refused(event, customer):
    with clock.frozen(event.starts_at):
        assert "EVENT_STARTED" in rules(hold(customer, event, ["C-1", "C-2"]))
