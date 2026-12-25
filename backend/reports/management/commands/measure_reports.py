import statistics
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.models import Count
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from bookings.models import Booking
from catalog.models import Event

LIMIT_MS = 300


class Command(BaseCommand):
    help = "Time every report endpoint on the event with the most bookings. Fails above 300 ms."

    def add_arguments(self, parser):
        parser.add_argument("--runs", type=int, default=9)

    def handle(self, *args, runs: int, **options):
        event = Event.objects.annotate(size=Count("bookings")).order_by("-size").first()
        client = APIClient(headers={"host": "localhost"})
        client.force_login(event.organizer)
        base = f"/organizer/events/{event.pk}"
        full = "first=2026-09-01&last=2026-12-15"
        deep = self.page_5000(event)
        pages = {
            "summary, all days": f"summary?{full}",
            "summary, one week": "summary?first=2026-10-05&last=2026-10-11",
            "bookings, page 1": f"bookings?{full}",
            "bookings, page 1, 100 rows": f"bookings?{full}&size=100",
            "bookings, page 5,000": f"bookings?{full}&{deep}",
            "bookings, first week of the sale": "bookings?first=2026-09-01&last=2026-09-07",
            "bookings, search one customer": f"bookings?{full}&email=rahim.{event.pk}.1600",
            "bookings, search a common name": f"bookings?{full}&email=rahim",
            "bookings, search finds nobody": f"bookings?{full}&email=nobody.here",
            "bookings, status without matches": f"bookings?{full}&status=cancelled",
        }
        self.stdout.write(f"{event.name}: median and slowest of {runs} requests")
        slowest = 0.0
        for name, path in pages.items():
            client.get(f"{base}/{path}")  # warm up
            times = []
            for _ in range(runs):
                start = time.perf_counter()
                response = client.get(f"{base}/{path}")
                times.append((time.perf_counter() - start) * 1000)
            if response.status_code != 200:
                raise CommandError(f"{name}: {response.status_code} {response.content[:200]}")
            with CaptureQueriesContext(connection) as queries:
                client.get(f"{base}/{path}")
            rows = len(response.json().get("bookings", response.json().get("days", [])))
            slowest = max(slowest, max(times))
            self.stdout.write(
                f"{name:<34}{statistics.median(times):>8.0f} ms{max(times):>8.0f} ms{len(queries):>4} queries{rows:>5} rows"
            )
        if slowest > LIMIT_MS:
            raise CommandError(f"Slowest request took {slowest:.0f} ms, the limit is {LIMIT_MS} ms")

    def page_5000(self, event: Event) -> str:
        """The cursor of page 5,000 with 25 bookings each."""
        skipped = 4_999 * 25
        row = Booking.objects.filter(event=event).order_by("-held_at", "-pk")[skipped - 1 : skipped].get()
        return f"before={row.pk}"
