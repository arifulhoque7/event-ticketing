"""Report numbers on the Appendix B bookings, and who may read them."""

import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from accounts.models import User
from catalog.models import Event
from common import clock
from tests.conftest import dhaka

pytestmark = pytest.mark.django_db
RANGE = "first=2026-12-29&last=2027-01-11"


@pytest.fixture
def organizer(db) -> APIClient:
    call_command("seed")
    client = APIClient()
    client.event = Event.objects.get()
    client.force_login(client.event.organizer)
    return client


def test_revenue_is_grouped_by_dhaka_day_with_empty_days(organizer):
    days = organizer.get(f"/organizer/events/{organizer.event.pk}/summary?{RANGE}").json()["days"]
    assert len(days) == 14
    assert {d["date"]: (d["revenue_poisha"] // 100, d["bookings"]) for d in days if d["bookings"]} == {
        "2026-12-30": (7508, 1),
        "2026-12-31": (7808 + 3623, 2),
        "2027-01-01": (4117, 1),
        "2027-01-10": (7910 + 20444, 2),
    }


def test_sections_and_refunds_after_a_cancellation(organizer):
    customer = APIClient()
    customer.force_login(User.objects.get(email="customer@example.com"))
    [booking] = [b for b in customer.get("/bookings").json()["bookings"] if b["seats"][0]["label"] == "C-1"]
    with clock.frozen(dhaka("2027-01-11 12:00:00")):
        refunded = customer.post(f"/bookings/{booking['id']}/cancel", {"seats": ["C-3", "C-4"]}, format="json")
    data = organizer.get(f"/organizer/events/{organizer.event.pk}/summary?{RANGE}").json()
    assert {s["name"]: (s["sold"], s["occupancy_percent"]) for s in data["sections"]} == {
        "VIP": (8, "40.00"), "GOLD": (5, "10.42"), "SILVER": (7, "7.78"),
    }
    assert data["refunds_poisha"] == refunded.json()["refunded_poisha"] > 0


def test_booking_list_pages_filters_and_search(organizer, django_assert_num_queries):
    url = f"/organizer/events/{organizer.event.pk}/bookings?{RANGE}"
    first = organizer.get(url + "&size=4").json()
    second = organizer.get(url + f"&size=4&before={first['next_before']}").json()
    assert (len(first["bookings"]), len(second["bookings"]), second["next_before"]) == (4, 2, None)
    assert not {b["id"] for b in first["bookings"]} & {b["id"] for b in second["bookings"]}
    assert len(organizer.get(url + "&email=CUSTOMER@").json()["bookings"]) == 6
    assert organizer.get(url + "&email=nobody").json()["bookings"] == []
    assert organizer.get(url + "&status=cancelled").json()["bookings"] == []
    for size in (1, 6):
        with django_assert_num_queries(7):
            organizer.get(url + f"&size={size}")


def test_tc20_reports_are_only_for_the_organizer_of_the_event(organizer):
    client = APIClient()
    client.force_login(User.objects.get(email="customer@example.com"))
    stranger = User.objects.create_user("other@example.com", "pw", User.Role.ORGANIZER)
    for page in ("summary", "bookings"):
        url = f"/organizer/events/{organizer.event.pk}/{page}?{RANGE}"
        client.force_login(User.objects.get(email="customer@example.com"))
        assert client.get(url).status_code == 403
        client.force_login(stranger)
        assert client.get(url).status_code == 404


@pytest.mark.parametrize("bad", ["", "first=2027-01-02&last=2027-01-01", "first=2020-01-01&last=2027-01-01", "first=x&last=y"])
def test_bad_date_range_is_refused(organizer, bad):
    assert organizer.get(f"/organizer/events/{organizer.event.pk}/summary?{bad}").status_code == 400
