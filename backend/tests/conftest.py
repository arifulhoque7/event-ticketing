import json
import threading
import uuid
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from rest_framework.test import APIClient

from accounts.models import User
from bookings.models import Booking, BookingSeat
from catalog import venue
from catalog.models import Event, Seat
from common import clock
from payments.signature import sign

DHAKA = ZoneInfo("Asia/Dhaka")
SECRET = "whsec_fullstack_test"
VENUE = json.loads((Path(venue.__file__).parent / "fixtures" / "dhaka_winter_concert.json").read_text())


def dhaka(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=DHAKA)


BEFORE_NEW_YEAR = dhaka("2026-12-31 23:59:59")
NEW_YEAR = dhaka("2027-01-01 00:00:00")


@pytest.fixture
def event(db) -> Event:
    User.objects.create_user("organizer@example.com", "pw", User.Role.ORGANIZER)
    return venue.load_venue(VENUE)


@pytest.fixture
def new_customer(db) -> Callable[[], APIClient]:
    def create() -> APIClient:
        client = APIClient()
        client.user = User.objects.create_user(f"{uuid.uuid4().hex}@example.com", "pw")
        client.force_login(client.user)
        return client

    return create


@pytest.fixture
def customer(new_customer) -> APIClient:
    return new_customer()


def hold(client: APIClient, event: Event, seats: Sequence[str], coupon: str = "", key: str | None = None):
    return client.post(
        "/holds",
        {"event": event.pk, "seats": list(seats), "coupon": coupon},
        format="json",
        headers={"Idempotency-Key": key or uuid.uuid4().hex},
    )


def sell(event: Event, seats: Sequence[str]) -> Booking:
    """Put seats in the sold state directly, without the rules, to prepare a scenario."""
    booking = Booking.objects.create(
        customer=User.objects.create_user(f"{uuid.uuid4().hex}@example.com", "pw"),
        event=event,
        status="paid",
        idempotency_key=uuid.uuid4().hex,
        held_at=clock.now(),
        expires_at=clock.now(),
        paid_at=clock.now(),
        **dict.fromkeys(
            [
                f"{name}_poisha"
                for name in ("gross", "early_bird", "subtotal", "discount", "service_fee", "vat", "payable")
            ],
            0,
        ),
    )
    for seat in Seat.objects.filter(event=event, label__in=seats):
        BookingSeat.objects.create(
            booking=booking, seat=seat, section=seat.row.section, sold_at=clock.now(),
            price_poisha=0, early_bird_poisha=0, net_poisha=0
        )
    return booking


def start_payment(client: APIClient, booking_id: int) -> str:
    response = client.post(f"/bookings/{booking_id}/payments")
    assert response.status_code == 201, response.content
    return response.json()["ref"]


def event_body(ref: str, amount: int, type_: str = "payment.succeeded", event_id: str = "evt_1") -> bytes:
    return json.dumps(
        {"event_id": event_id, "type": type_, "payment_ref": ref, "amount": amount}, separators=(",", ":")
    ).encode()


def send_webhook(body: bytes, *, signed_at: int | None = None, signature: str | None = None):
    timestamp = signed_at if signed_at is not None else int(clock.now().timestamp())
    return APIClient().post(
        "/webhooks/payment",
        body,
        content_type="application/json",
        headers={"X-Timestamp": str(timestamp), "X-Signature": signature or sign(SECRET, timestamp, body)},
    )


def pay(client: APIClient, booking: dict) -> str:
    ref = start_payment(client, booking["id"])
    assert send_webhook(event_body(ref, booking["price"]["payable_poisha"] // 100)).status_code == 200
    return ref


def in_parallel(*jobs: Callable):
    """Run every job in its own thread, so on its own database connection, released at the same instant."""
    barrier = threading.Barrier(len(jobs))

    def run(job):
        try:
            connection.ensure_connection()
            barrier.wait(timeout=30)
            return job()
        finally:
            connection.close()

    with ThreadPoolExecutor(len(jobs)) as pool:
        return [future.result(timeout=60) for future in [pool.submit(run, job) for job in jobs]]
