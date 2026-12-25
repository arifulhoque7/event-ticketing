import random
import uuid
from datetime import UTC, datetime, timedelta

from django.core.management.base import BaseCommand
from django.db import connection, transaction

from accounts.models import User
from bookings.models import Booking, BookingSeat, SeatRefund, Ticket
from bookings.pricing import percent
from bookings.services import quote_seats
from catalog.models import Event, Row, Seat
from catalog.venue import load_venue
from payments.models import Payment

SEATS_PER_ROW = 40
GROUP_SIZES = [1, 2, 3, 2, 4, 2, 3, 2, 1, 5, 2, 3, 2, 4, 1, 3]  # adds up to one full row
SALE_STARTS = datetime(2026, 9, 1, 4, 0, tzinfo=UTC)
SALE_DAYS = 100
QUIET_DAY = 50  # nobody buys on this day, so the reports have an empty day to show
SECTIONS = [("Front", 5000, 1.0), ("Left", 3000, 0.9), ("Right", 3000, 0.8), ("Middle", 2500, 0.95),
            ("Back", 1500, 0.7), ("Balcony", 1000, 0.5)]  # name, price, share of the rows that is sold


class Command(BaseCommand):
    help = "Create a large past event with many paid bookings, to measure the organizer reports."

    def add_arguments(self, parser):
        parser.add_argument("--bookings", type=int, default=200_000)
        parser.add_argument("--customers", type=int, default=20_000)
        parser.add_argument("--organizer", default="organizer@example.com")

    @transaction.atomic
    def handle(self, *args, bookings: int, customers: int, organizer: str, **options):
        rng = random.Random(2026)  # the same data on every run
        event = self.create_event(bookings, organizer)
        self.stdout.write(f"Event {event.pk}: {event.seats.count()} seats")
        customer_ids = self.create_customers(event, customers)
        self.create_bookings(event, bookings, customer_ids, rng)
        with connection.cursor() as cursor:
            cursor.execute("ANALYZE")
        self.stdout.write(f"Created {bookings} paid bookings")

    def create_event(self, bookings: int, organizer: str) -> Event:
        sold_rows = -(-bookings // len(GROUP_SIZES) // len(SECTIONS))
        return load_venue(
            {
                "organizer": organizer,
                "name": f"Big test event, {bookings:,} bookings",
                "starts_at": "2026-12-15T19:00:00+06:00",
                "timezone": "Asia/Dhaka",
                "hold_minutes": 8,
                "max_seats_per_booking": 6,
                "service_fee": {"rate_bps": 250, "min_bdt": 40, "max_bdt": 150},
                "vat_bps": 500,
                "sections": [
                    {
                        "name": name,
                        "price_bdt": price,
                        "rows": [f"{letter}{n}" for n in range(1, int((sold_rows + 1) / share) + 1)],
                        "seats_per_row": SEATS_PER_ROW,
                    }
                    for letter, (name, price, share) in zip("ABCDEF", SECTIONS)
                ],
                "promotions": [
                    {"code": "P1", "name": "Early bird", "kind": "seat", "rate_bps": 1200,
                     "sections": ["Middle", "Back", "Balcony"], "ends_at": "2026-10-01T00:00:00+06:00"},
                    {"code": "P2", "name": "Group", "kind": "booking", "rate_bps": 800, "min_seats": 4},
                ],
                "refund_tiers": [{"min_hours_before": 72, "rate_bps": 9000}],
            }
        )

    def create_customers(self, event: Event, count: int) -> list[int]:
        names = ["rahim", "karim", "nusrat", "tania", "sajid", "mitu", "farhan", "lamia"]
        users = User.objects.bulk_create(
            [
                # "!" is no valid password hash, so nobody can sign in as these customers
                User(email=f"{names[n % len(names)]}.{event.pk}.{n}@example.com", password="!")
                for n in range(count)
            ],
            batch_size=5_000,
        )
        return [user.pk for user in users]

    def create_bookings(self, event: Event, count: int, customer_ids: list[int], rng: random.Random):
        groups = self.seat_groups(event, count)
        rng.shuffle(groups)
        seconds = sorted(self.random_second(rng) for _ in range(count))
        early_bird_ends = event.promotions.get(code="P1").ends_at
        prices: dict = {}
        booking_id, seat_id = next_id(Booking), next_id(BookingSeat)
        rows: dict = {model: [] for model in (Booking, BookingSeat, Payment, Ticket, SeatRefund)}

        for group, second in zip(groups, seconds):
            held_at = SALE_STARTS + timedelta(seconds=second)
            paid_at = held_at + timedelta(seconds=rng.randint(20, 400))
            # The price depends only on section, group size and the early bird date: ask the engine once for each.
            key = (group[0].row.section_id, len(group), held_at < early_bird_ends)
            if key not in prices:
                prices[key] = quote_seats(event, group, "", held_at)
            quote = prices[key]
            rows[Booking].append(
                (booking_id, rng.choice(customer_ids), event.pk, "paid", uuid.UUID(int=rng.getrandbits(128)).hex, "", "",
                 held_at, held_at + timedelta(minutes=8), paid_at, quote.gross, quote.early_bird, quote.subtotal,
                 quote.discount, quote.discount_code, quote.service_fee, quote.vat, quote.payable)
            )
            rows[Payment].append((booking_id, f"PAY-{event.pk}-{booking_id}", quote.payable // 100, "succeeded", "", held_at))
            cancelled = 0 if len(group) > 1 and rng.random() < 0.04 else None
            for index, (seat, priced) in enumerate(zip(group, quote.seats)):
                rows[BookingSeat].append(
                    (seat_id, booking_id, seat.pk, seat.row.section_id, index != cancelled, paid_at, priced.price, priced.early_bird, priced.net)
                )
                if index == cancelled:
                    rows[SeatRefund].append((seat_id, 9000, percent(priced.net, 9000), paid_at + timedelta(hours=1)))
                else:
                    rows[Ticket].append((seat_id, uuid.UUID(int=rng.getrandbits(128)), paid_at))
                seat_id += 1
            booking_id += 1

        copy(Booking, "id customer_id event_id status idempotency_key request_hash coupon_code held_at expires_at "
             "paid_at gross_poisha early_bird_poisha subtotal_poisha discount_poisha discount_code "
             "service_fee_poisha vat_poisha payable_poisha", rows[Booking])
        copy(BookingSeat, "id booking_id seat_id section_id active sold_at price_poisha early_bird_poisha net_poisha", rows[BookingSeat])
        copy(Payment, "booking_id ref amount_bdt status problem created_at", rows[Payment])
        copy(Ticket, "booking_seat_id code issued_at", rows[Ticket])
        copy(SeatRefund, "booking_seat_id rate_bps amount_poisha created_at", rows[SeatRefund])

    def seat_groups(self, event: Event, count: int) -> list[list[Seat]]:
        """Groups of neighbours that fill whole rows, spread evenly over the sections."""
        per_section = -(-count // len(GROUP_SIZES) // len(SECTIONS))
        groups: list[list[Seat]] = []
        for section in event.sections.all():
            rows = Row.objects.filter(section=section).prefetch_related("seats").order_by("position")[:per_section]
            for row in rows:
                seats = iter(sorted(row.seats.all(), key=lambda s: s.number))
                for seat in row.seats.all():
                    seat.row = row
                groups += [[next(seats) for _ in range(size)] for size in GROUP_SIZES]
        return groups[:count]

    @staticmethod
    def random_second(rng: random.Random) -> int:
        day = rng.randrange(SALE_DAYS - 1)
        day += day >= QUIET_DAY
        return day * 86_400 + rng.randrange(14 * 3600)


def next_id(model) -> int:
    with connection.cursor() as cursor:
        cursor.execute("SELECT nextval(pg_get_serial_sequence(%s, 'id'))", [model._meta.db_table])
        return cursor.fetchone()[0]


def copy(model, columns: str, rows: list[tuple]) -> None:
    """PostgreSQL COPY: many times faster than INSERT for this many rows."""
    table, names = model._meta.db_table, columns.split()
    with connection.cursor() as cursor:
        with cursor.copy(f"COPY {table} ({', '.join(names)}) FROM STDIN") as stream:
            for row in rows:
                stream.write_row(row)
        if "id" in names and rows:
            cursor.execute("SELECT setval(pg_get_serial_sequence(%s, 'id'), %s)", [table, rows[-1][0]])
