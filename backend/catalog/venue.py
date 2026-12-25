"""Creates an event from a venue file. A new venue is a new JSON file, not new code."""

from datetime import datetime

from django.db import transaction

from accounts.models import User
from catalog.models import Event, Promotion, RefundTier, Row, Seat, Section


@transaction.atomic
def load_venue(data: dict) -> Event:
    fee = data["service_fee"]
    event = Event.objects.create(
        organizer=User.objects.get(email=data["organizer"], role=User.Role.ORGANIZER),
        name=data["name"],
        starts_at=datetime.fromisoformat(data["starts_at"]),
        timezone=data["timezone"],
        hold_minutes=data["hold_minutes"],
        max_seats_per_booking=data["max_seats_per_booking"],
        allow_pair_split=data.get("allow_pair_split", True),
        service_fee_bps=fee["rate_bps"],
        service_fee_min_poisha=fee["min_bdt"] * 100,
        service_fee_max_poisha=fee["max_bdt"] * 100,
        vat_bps=data["vat_bps"],
    )

    sections: dict[str, Section] = {}
    rows: list[Row] = []
    seats: list[Seat] = []
    for position, item in enumerate(data["sections"]):
        section = Section.objects.create(
            event=event,
            name=item["name"],
            price_poisha=item["price_bdt"] * 100,
            position=position,
            seat_count=len(item["rows"]) * item["seats_per_row"],
        )
        sections[section.name] = section
        for label in item["rows"]:
            row = Row(event=event, section=section, label=label, position=len(rows))
            rows.append(row)
            seats += [
                Seat(event=event, row=row, number=n, label=f"{label}-{n}") for n in range(1, item["seats_per_row"] + 1)
            ]
    Row.objects.bulk_create(rows, batch_size=5_000)
    Seat.objects.bulk_create(seats, batch_size=5_000)

    for priority, item in enumerate(data["promotions"]):
        promotion = Promotion.objects.create(
            event=event,
            code=item["code"],
            name=item["name"],
            kind=item["kind"],
            rate_bps=item["rate_bps"],
            priority=priority,
            coupon_code=item.get("coupon_code", ""),
            min_seats=item.get("min_seats", 0),
            min_subtotal_poisha=item.get("min_subtotal_bdt", 0) * 100,
            cap_poisha=item["cap_bdt"] * 100 if "cap_bdt" in item else None,
            ends_at=datetime.fromisoformat(item["ends_at"]) if "ends_at" in item else None,
        )
        promotion.sections.set(sections[name] for name in item.get("sections", []))

    RefundTier.objects.bulk_create(RefundTier(event=event, **tier) for tier in data["refund_tiers"])
    return event
