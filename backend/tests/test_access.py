"""Part E and the REST half of TC-20."""

import pytest
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from accounts.models import User
from bookings.models import Booking, Ticket
from common import clock
from tests.conftest import BEFORE_NEW_YEAR, NEW_YEAR, hold

pytestmark = pytest.mark.django_db


def test_tc20_somebody_elses_booking_is_404(event, new_customer):
    a, b = new_customer(), new_customer()
    booking = hold(a, event, ["C-1", "C-2"]).json()["id"]
    assert a.get(f"/bookings/{booking}").status_code == 200
    assert b.get(f"/bookings/{booking}").status_code == 404
    assert b.post(f"/bookings/{booking}/payments").status_code == 404
    assert b.post(f"/bookings/{booking}/cancel", {"seats": ["C-1"]}, format="json").status_code == 404
    assert b.get("/bookings").json() == {"bookings": []}


def test_organizer_pages_are_for_the_organizer_of_that_event(event, customer):
    url = f"/organizer/events/{event.pk}/payment-problems"
    assert customer.get(url).status_code == 403
    other = APIClient()
    other.force_login(User.objects.create_user("other@example.com", "pw", User.Role.ORGANIZER))
    assert other.get(url).status_code == 404
    other.force_login(event.organizer)
    assert other.get(url).status_code == 200


def test_signed_out_requests_get_401(event):
    assert hold(APIClient(), event, ["C-1"]).status_code == 401
    assert APIClient().get("/bookings").status_code == 401


def test_organizer_cannot_hold_seats(event):
    client = APIClient()
    client.force_login(event.organizer)
    assert hold(client, event, ["C-1", "C-2"]).status_code == 403


def test_hold_rate_limit_is_per_account(event, new_customer, settings):
    settings.HOLD_REQUESTS_PER_MINUTE = 2
    a, b = new_customer(), new_customer()
    with clock.frozen(BEFORE_NEW_YEAR):
        assert [hold(a, event, ["C-1", "C-2"], key="k").status_code for _ in range(3)] == [201, 201, 429]
        assert hold(b, event, ["D-1", "D-2"]).status_code == 201
    with clock.frozen(NEW_YEAR):
        assert hold(a, event, ["C-1", "C-2"], key="k").status_code == 201


def test_sign_in_needs_a_csrf_token_and_sets_an_httponly_cookie(event):
    User.objects.create_user("Customer@Example.com", "right")
    client = APIClient(enforce_csrf_checks=True)
    good = {"email": "customer@example.com", "password": "right"}
    assert client.post("/auth/login", good, format="json").status_code == 403
    assert client.get("/auth/me").json() == {"user": None}
    csrf = {"X-CSRFToken": client.cookies["csrftoken"].value}
    assert client.post("/auth/login", {**good, "password": "wrong"}, format="json", headers=csrf).status_code == 400
    response = client.post("/auth/login", good, format="json", headers=csrf)
    assert response.json()["role"] == "customer"
    assert response.cookies["sessionid"]["httponly"]
    # signed in, but without the token: refused
    assert client.post("/bookings/1/cancel", {"seats": ["C-1"]}, format="json").status_code == 403


def test_booking_list_query_count_does_not_grow(event, customer):
    counts = []
    for seats in (["C-1", "C-2"], ["D-1", "D-2"], ["G-1", "G-2", "G-3"]):
        hold(customer, event, seats)
        with CaptureQueriesContext(connection) as queries:
            assert len(customer.get("/bookings").json()["bookings"]) == len(counts) + 1
        counts.append(len(queries))
    assert len(set(counts)) == 1


@pytest.mark.django_db(transaction=True)
def test_seed_command_gives_six_paid_bookings_and_runs_once():
    call_command("seed")
    call_command("seed")
    assert list(Booking.objects.values_list("status", flat=True)) == ["paid"] * 6
    assert Ticket.objects.count() == 22
