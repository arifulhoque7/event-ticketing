import json
from datetime import datetime
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import User
from bookings.services import create_hold
from catalog import venue
from catalog.models import Event
from common import clock
from payments.services import receive_event, start_payment

FIXTURES = Path(venue.__file__).parent / "fixtures"
PASSWORD = "ticket-demo-2026"  # test accounts only


class Command(BaseCommand):
    help = "Load the test users, the Appendix A event and the six Appendix B bookings. Runs once."

    @transaction.atomic
    def handle(self, *args, **options):
        if Event.objects.exists():
            self.stdout.write("Already seeded.")
            return
        User.objects.create_user("organizer@example.com", PASSWORD, User.Role.ORGANIZER)
        customer = User.objects.create_user("customer@example.com", PASSWORD)
        event = venue.load_venue(json.loads((FIXTURES / "dhaka_winter_concert.json").read_text()))

        # The seed bookings go through the real hold and payment code, at the time the brief gives.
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
            self.stdout.write(f"B{number}: payable {payment.amount_bdt} BDT")
