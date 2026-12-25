"""Server half of TC-20 and TC-21: who may listen, and what a listener hears."""

from datetime import timedelta

import pytest
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.conf import settings

from accounts.models import User
from bookings.tasks import expire_holds
from catalog.models import Event
from common import clock
from config.asgi import application
from tests.conftest import BEFORE_NEW_YEAR, hold, in_parallel, pay

pytestmark = pytest.mark.django_db(transaction=True)


def socket(client, event_id: int, origin: str = "http://localhost") -> WebsocketCommunicator:
    cookie = client.cookies.get(settings.SESSION_COOKIE_NAME)
    headers = [(b"origin", origin.encode())]
    if cookie:
        headers.append((b"cookie", f"{settings.SESSION_COOKIE_NAME}={cookie.value}".encode()))
    return WebsocketCommunicator(application, f"/ws/events/{event_id}", headers=headers)


def sign_in(client, user):
    # APIClient.force_login creates a real session, which is what the socket reads
    client.force_login(user)
    return client


async def connects(client, event_id, **kwargs) -> bool:
    ws = socket(client, event_id, **kwargs)
    connected, _ = await ws.connect()
    await ws.disconnect()
    return connected


@pytest.mark.asyncio
async def test_tc20_socket_checks_who_is_listening(event, customer, client, new_customer):
    assert await connects(customer, event.pk)
    assert not await connects(client, event.pk)  # signed out
    assert not await connects(customer, event.pk + 999)
    assert not await connects(customer, event.pk, origin="https://evil.example")
    stranger = await sync_to_async(User.objects.create_user)("other@example.com", "pw", User.Role.ORGANIZER)
    await sync_to_async(sign_in)(client, stranger)
    assert not await connects(client, event.pk)
    await sync_to_async(sign_in)(client, event.organizer)
    assert await connects(client, event.pk)


@pytest.mark.asyncio
async def test_tc21_every_seat_change_arrives_within_a_second(event, customer, new_customer):
    buyer = await sync_to_async(new_customer)()
    ws = socket(customer, event.pk)
    await ws.connect()

    booking = (await sync_to_async(hold)(buyer, event, ["C-1", "C-2"])).json()
    message = await ws.receive_json_from(timeout=1)
    assert message["version"] == 1
    assert {s["label"]: s["state"] for s in message["seats"]} == {"C-1": "held", "C-2": "held"}
    assert message["seats"][0]["until"] == booking["expires_at"]

    await sync_to_async(pay)(buyer, booking)
    message = await ws.receive_json_from(timeout=1)
    assert (message["version"], {s["state"] for s in message["seats"]}) == (2, {"sold"})

    await sync_to_async(buyer.post)(f"/bookings/{booking['id']}/cancel", {"seats": ["C-1"]}, format="json")
    message = await ws.receive_json_from(timeout=1)
    assert (message["version"], message["seats"]) == (3, [{"label": "C-1", "state": "free"}])

    await ws.send_to(text_data="ping")
    assert await ws.receive_json_from(timeout=1) == {"type": "pong", "version": 3}
    await ws.disconnect()


def test_versions_have_no_gaps_when_holds_race(event, new_customer):
    rows = "CDEFGHJKLM"
    clients = [new_customer() for _ in rows]
    responses = in_parallel(
        *[lambda c=c, r=r: hold(c, event, [f"{r}-1", f"{r}-2"]) for c, r in zip(clients, rows)]
    )
    assert [r.status_code for r in responses] == [201] * 10
    event.refresh_from_db()
    assert event.seat_version == 10


def test_refused_hold_does_not_change_the_version(event, customer):
    assert hold(customer, event, ["C-2"]).status_code == 422
    assert Event.objects.get().seat_version == 0


def test_seat_map_shows_the_states_and_my_hold(event, customer, new_customer, django_assert_num_queries):
    with clock.frozen(BEFORE_NEW_YEAR):
        mine = hold(customer, event, ["C-1", "C-2"]).json()
        theirs = hold(new_customer(), event, ["G-1", "G-2"]).json()
        with django_assert_num_queries(10):
            data = customer.get(f"/events/{event.pk}/seat-map").json()
    seats = {s["label"]: s for section in data["sections"] for row in section["rows"] for s in row["seats"]}
    assert len(seats) == 158
    assert seats["C-1"]["state"] == seats["G-1"]["state"] == "held"
    assert seats["G-1"]["until"] == theirs["expires_at"]
    assert seats["C-3"]["state"] == "free"
    assert data["my_hold"] == {"booking": mine["id"], "expires_at": mine["expires_at"]}
    assert data["version"] == 2


def test_expired_hold_is_free_on_the_map_and_the_worker_announces_it(event, customer):
    with clock.frozen(BEFORE_NEW_YEAR):
        hold(customer, event, ["C-1", "C-2"])
    with clock.frozen(BEFORE_NEW_YEAR + timedelta(minutes=8)):
        data = customer.get(f"/events/{event.pk}/seat-map").json()
        assert data["my_hold"] is None
        assert {s["state"] for sec in data["sections"] for r in sec["rows"] for s in r["seats"]} == {"free"}
        expire_holds()
    assert Event.objects.get().seat_version == 2


def test_customer_can_give_a_hold_back(event, customer, new_customer):
    booking = hold(customer, event, ["C-1", "C-2"]).json()["id"]
    assert new_customer().post(f"/bookings/{booking}/release").status_code == 404
    assert customer.post(f"/bookings/{booking}/release").status_code == 204
    assert customer.post(f"/bookings/{booking}/release").status_code == 409
    assert hold(new_customer(), event, ["C-1", "C-2"]).status_code == 201


def test_preview_gives_the_price_and_the_violations_without_holding(event, customer):
    with clock.frozen(BEFORE_NEW_YEAR):
        url = f"/events/{event.pk}/preview"
        good = customer.post(
            url, {"seats": ["C-1", "C-2", "G-1", "G-2", "G-3"], "coupon": "STAGE15"}, format="json"
        ).json()
        assert good["violations"] == []
        assert good["price"]["payable_poisha"] == 722_000
        assert good["price"]["discount_name"] == "Coupon STAGE15"
        assert not good["price"]["coupon_not_used"]
        lonely = customer.post(url, {"seats": ["C-2"], "coupon": "NOPE"}, format="json").json()
        assert lonely["violations"][0]["seats"] == ["C-1"]
        assert lonely["price"]["coupon_not_used"]
    assert Event.objects.get().seat_version == 0


def test_best_seats_are_in_front_near_the_middle_and_bookable(event, customer, new_customer):
    gold = event.sections.get(name="GOLD").pk
    url = f"/events/{event.pk}/best-seats?section={gold}&count="
    assert customer.get(url + "2").json() == {"seats": ["C-6", "C-7"]}
    assert hold(new_customer(), event, ["C-6", "C-7"]).status_code == 201
    second = customer.get(url + "2").json()["seats"]
    assert second[0].startswith("C-")
    assert hold(customer, event, second).status_code == 201
    assert customer.get(url + "13").json() == {"seats": []}
