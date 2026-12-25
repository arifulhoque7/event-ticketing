from collections import deque
from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import User
from bookings.seat_rules import new_lonely_seats
from bookings.services import cancel_seats
from catalog.management.commands.seed import load_bookings, load_concert
from common import clock
from payments.signature import sign
from reports.queries import sales_per_day, sales_per_section


def bdt(poisha: int) -> str:
    return f"{poisha / 100:,.2f}"


class Command(BaseCommand):
    help = "Print the answers for ANSWERS.md. Works on its own copy of the seed data and rolls it back."

    def handle(self, *args, **options):
        with transaction.atomic():
            organizer = User.objects.create_user("answers.organizer@example.com", "x", User.Role.ORGANIZER)
            customer = User.objects.create_user("answers.customer@example.com", "x")
            event = load_concert(organizer=organizer.email)
            bookings = load_bookings(customer, event)
            self.q1(bookings)
            self.q2(event, bookings)
            self.q3(event, bookings[4])
            self.q4_and_q5(event, bookings[1])
            transaction.set_rollback(True)
        self.q6(12)
        self.q7()

    def say(self, *lines: str) -> None:
        self.stdout.write("\n".join(lines))

    def q1(self, bookings):
        self.say("Q1")
        for number, b in enumerate(bookings, start=1):
            self.say(
                f"  B{number}: gross {bdt(b.gross_poisha)}, early bird {bdt(b.early_bird_poisha)}, "
                f"{b.discount_code or 'no'} discount {bdt(b.discount_poisha)}, fee {bdt(b.service_fee_poisha)}, "
                f"VAT {bdt(b.vat_poisha)}, payable {b.payable_poisha // 100:,}"
            )
        self.say(f"  Total: {sum(b.payable_poisha for b in bookings) // 100:,}")

    def q2(self, event, bookings):
        self.say("", "Q2")
        for day in sales_per_day(event, date(2026, 12, 30), date(2027, 1, 10)):
            if day["bookings"]:
                self.say(f"  {day['date']}: {day['revenue_poisha'] // 100:,} from {day['bookings']} bookings")
        for number, b in enumerate(bookings, start=1):
            local = b.paid_at.astimezone(ZoneInfo(event.timezone)).date()
            if local != b.paid_at.date():
                self.say(f"  B{number}: {local} in Dhaka, but {b.paid_at.date()} in UTC")

    def q3(self, event, b):
        net = b.subtotal_poisha - b.discount_poisha
        coupon = event.promotions.get(coupon_code="STAGE15")
        self.say(
            "",
            "Q3",
            f"  Held at {b.held_at.astimezone(ZoneInfo(event.timezone))}; {coupon.name} is valid before "
            f"{coupon.ends_at.astimezone(ZoneInfo(event.timezone))}",
            f"  Gross {bdt(b.gross_poisha)}, early bird {bdt(b.early_bird_poisha)}, subtotal {bdt(b.subtotal_poisha)}",
            f"  Group: 8% x {bdt(b.subtotal_poisha)} = {b.subtotal_poisha * 8 / 10_000:.4f} -> {bdt(b.discount_poisha)}",
            f"  Subtotal - discount = {bdt(net)}",
            f"  Fee: 2.5% x {bdt(net)} = {net * 25 / 100_000:.4f}, at most 150 -> {bdt(b.service_fee_poisha)}",
            f"  VAT: 5% x {bdt(net + b.service_fee_poisha)} = {(net + b.service_fee_poisha) * 5 / 10_000:.4f}"
            f" -> {bdt(b.vat_poisha)}",
            f"  Payable: {bdt(net + b.service_fee_poisha + b.vat_poisha)} -> {b.payable_poisha // 100:,}",
        )

    def q4_and_q5(self, event, b2):
        with clock.frozen(datetime.fromisoformat("2027-01-12T13:00:01Z")):
            left = event.starts_at - clock.now()
            cancel_seats(b2, ["C-3", "C-4"])
        self.say("", "Q4", f"  Time left before the event: {left}")
        total = 0
        for seat in b2.seats.filter(refund__isnull=False).select_related("seat", "refund").order_by("seat__number"):
            total += seat.refund.amount_poisha
            self.say(
                f"  {seat.seat.label}: net {bdt(seat.net_poisha)} x {seat.refund.rate_bps / 100:.0f}% = "
                f"{bdt(seat.refund.amount_poisha)}"
            )
        self.say(f"  Refund: {bdt(total)}", "", "Q5")
        for s in sales_per_section(event, date(2026, 12, 30), date(2027, 1, 12)):
            self.say(f"  {s['name']}: {s['sold']} of {s['seats']} = {s['occupancy_percent']}%")

    def q6(self, size: int):
        """Try every order in which single seats can be sold, and stop at the first full stop."""
        row = [f"C-{n}" for n in range(1, size + 1)]
        queue, seen = deque([frozenset()]), {frozenset()}
        while queue:  # breadth first, so the first dead end has the fewest sold seats
            sold = queue.popleft()
            possible = [s for s in row if s not in sold and not new_lonely_seats(row, sold, {s}, False)]
            if not possible:
                picture = " ".join("X" if s in sold else "_" for s in row)
                self.say("", "Q6", f"  Fewest: {len(sold)} sold ({', '.join(s for s in row if s in sold)})", f"  {picture}")
                return
            for seat in possible:
                if (after := sold | {seat}) not in seen:
                    seen.add(after)
                    queue.append(after)

    def q7(self):
        body = b'{"event_id":"evt_1002","type":"payment.failed","payment_ref":"PAY-1002","amount":4060}'
        self.say("", "Q7", f"  {sign('whsec_fullstack_test', 1798700300, body)}")
