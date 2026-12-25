import json
from pathlib import Path

from django.core.management.base import BaseCommand

from catalog.venue import load_venue


class Command(BaseCommand):
    help = "Create an event, with its seats, prices and promotions, from a venue JSON file."

    def add_arguments(self, parser):
        parser.add_argument("path", type=Path)

    def handle(self, *args, path: Path, **options):
        event = load_venue(json.loads(path.read_text()))
        self.stdout.write(f"Created event {event.pk}: {event.name}")
