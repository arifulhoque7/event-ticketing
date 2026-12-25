"""Report numbers on the Appendix B bookings, and who may read them."""

import pytest
from django.core.management import call_command
from django.db import connection
from django.db.models import Sum
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from accounts.models import User
from bookings.models import Booking, BookingSeat, SeatRefund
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


def test_booking_list_pages_filters_and_search(organizer):
    url = f"/organizer/events/{organizer.event.pk}/bookings?{RANGE}"
    first = organizer.get(url + "&size=4").json()
    second = organizer.get(url + f"&size=4&before={first['next_before']}").json()
    assert (len(first["bookings"]), len(second["bookings"]), second["next_before"]) == (4, 2, None)
    assert not {b["id"] for b in first["bookings"]} & {b["id"] for b in second["bookings"]}
    assert len(organizer.get(url + "&email=CUSTOMER@").json()["bookings"]) == 6
    assert organizer.get(url + "&email=nobody").json()["bookings"] == []
    assert organizer.get(url + "&status=cancelled").json()["bookings"] == []


def test_tc22_big_event_and_a_fixed_number_of_queries(db):
    """The 300 ms half of TC-22 needs the full data: `manage.py measure_reports` checks it."""
    organizer = User.objects.create_user("organizer@example.com", "pw", User.Role.ORGANIZER)
    call_command("create_big_event", bookings=500, customers=50)
    event = Event.objects.get()
    client = APIClient()
    client.force_login(organizer)
    days = "first=2026-09-01&last=2026-12-15"

    def count_queries(path: str) -> tuple[int, dict]:
        with CaptureQueriesContext(connection) as queries:
            response = client.get(f"/organizer/events/{event.pk}/{path}")
        assert response.status_code == 200, response.content
        return len(queries), response.json()

    ten, page = count_queries(f"bookings?{days}&size=10")
    hundred, big_page = count_queries(f"bookings?{days}&size=100")
    assert (len(page["bookings"]), len(big_page["bookings"])) == (10, 100)
    assert ten == hundred

    one_day, _ = count_queries("summary?first=2026-09-01&last=2026-09-01")
    all_days, summary = count_queries(f"summary?{days}")
    assert one_day == all_days
    assert sum(day["bookings"] for day in summary["days"]) == 500
    assert sum(day["revenue_poisha"] for day in summary["days"]) == (
        Booking.objects.aggregate(total=Sum("payable_poisha"))["total"]
    )
    assert sum(s["sold"] for s in summary["sections"]) == BookingSeat.objects.filter(active=True).count()
    assert summary["refunds_poisha"] == SeatRefund.objects.aggregate(total=Sum("amount_poisha"))["total"] > 0


def test_paging_through_the_whole_list_shows_every_booking_once(db):
    organizer = User.objects.create_user("organizer@example.com", "pw", User.Role.ORGANIZER)
    call_command("create_big_event", bookings=230, customers=10)
    # equal times are the hard case for paging
    Booking.objects.filter(pk__in=Booking.objects.order_by("held_at").values("pk")[50:120]).update(
        held_at=dhaka("2026-10-01 12:00:00")
    )
    client = APIClient()
    client.force_login(organizer)
    seen, before = [], ""
    while True:
        page = client.get(
            f"/organizer/events/{Event.objects.get().pk}/bookings?first=2026-09-01&last=2026-12-15&size=25{before}"
        ).json()
        seen += [b["id"] for b in page["bookings"]]
        if page["next_before"] is None:
            break
        before = f"&before={page['next_before']}"
    assert len(seen) == len(set(seen)) == 230
    assert seen == list(Booking.objects.order_by("-held_at", "-pk").values_list("pk", flat=True))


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


def test_answers_command_prints_every_answer_and_leaves_no_trace(db, capsys):
    call_command("answers")
    printed = capsys.readouterr().out
    for expected in (
        "Total: 51,410",
        "B5: 2027-01-10 in Dhaka, but 2027-01-09 in UTC",
        "Refund: 1,821.60",
        "GOLD: 5 of 48 = 10.42%",
        "Fewest: 4 sold",
    ):
        assert expected in printed
    assert not Event.objects.exists() and not User.objects.exists()
