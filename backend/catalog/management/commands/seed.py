import json
from datetime import datetime
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import User
from bookings.models import Booking
from bookings.services import create_hold
from catalog import venue
from catalog.models import Event
from common import clock
from payments.services import receive_event, start_payment

FIXTURES = Path(venue.__file__).parent / "fixtures"


def load_concert(**changes) -> Event:
    return venue.load_venue({**json.loads((FIXTURES / "dhaka_winter_concert.json").read_text()), **changes})


def load_bookings(customer: User, event: Event) -> list[Booking]:
    """The Appendix B bookings, through the real hold and payment code, at the time the brief gives."""
    bookings = []
    for number, item in enumerate(json.loads((FIXTURES / "seed_bookings.json").read_text()), start=1):
        with clock.frozen(datetime.fromisoformat(item["at"])):
            booking, _ = create_hold(customer, event, item["seats"], item["coupon"], f"seed-B{number}")
            payment = start_payment(booking)
            paid = {
                "event_id": f"evt_seed_{number}",
                "type": "payment.succeeded",
                "payment_ref": payment.ref,
                "amount": payment.amount_bdt,
            }
            receive_event(json.dumps(paid).encode())
        booking.refresh_from_db()
        bookings.append(booking)
    return bookings


class Command(BaseCommand):
    help = "Load the test users, the Appendix A event and the six Appendix B bookings. Runs once."

    @transaction.atomic
    def handle(self, *args, **options):
        if Event.objects.exists():
            self.stdout.write("Already seeded.")
            return
        # Test accounts only: the password is the email address.
        User.objects.create_user("organizer@example.com", "organizer@example.com", User.Role.ORGANIZER)
        customer = User.objects.create_user("customer@example.com", "customer@example.com")
        for number, booking in enumerate(load_bookings(customer, load_concert()), start=1):
            self.stdout.write(f"B{number}: payable {booking.payable_poisha // 100} BDT")
