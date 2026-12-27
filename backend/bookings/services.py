"""Holds, cancellations and expiry.

Lock order, everywhere: rows by id, then bookings by id, then the payment, then the event's version.
"""

import hashlib
import json
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta

from django.db import IntegrityError, transaction

from bookings import pricing, seat_rules
from bookings.live import publish_seats
from bookings.models import Booking, BookingSeat, SeatRefund, occupied
from catalog.models import Event, Promotion, Row, Seat
from common import clock


@dataclass(frozen=True)
class Violation:
    rule: str
    seats: list[str]
    message: str


class HoldRejected(Exception):
    def __init__(self, violations: list[Violation]):
        self.violations = [asdict(v) for v in violations]
        self.taken = [seat for v in violations if v.rule == "SEAT_TAKEN" for seat in v.seats]


class IdempotencyKeyReused(Exception):
    pass


class CancelRejected(Exception):
    pass


def lock_rows(row_ids: Iterable[int]) -> None:
    list(Row.objects.select_for_update().filter(pk__in=set(row_ids)).order_by("pk").values_list("pk"))


def release_expired_holds(seat_ids: Iterable[int], now: datetime) -> list[int]:
    """Expire the overdue holds that still sit on these seats. The caller has locked the rows.

    Returns every seat that became free: an old hold can include seats the caller did not ask for.
    """
    overdue = (
        Booking.objects.select_for_update()
        .filter(
            pk__in=BookingSeat.objects.filter(seat__in=seat_ids, active=True).values("booking"),
            status=Booking.Status.HELD,
            expires_at__lte=now,
        )
        .order_by("pk")
    )
    return [seat_id for booking in overdue for seat_id in expire(booking)]


def expire(booking: Booking) -> list[int]:
    booking.transition(Booking.Status.EXPIRED)
    booking.save(update_fields=["status"])
    booking.seats.update(active=False)
    return list(booking.seats.values_list("seat_id", flat=True))


def create_hold(
    customer, event: Event, labels: Sequence[str], coupon: str, idempotency_key: str
) -> tuple[Booking, bool]:
    """Hold every seat or none. Returns the booking, and False when it is a replay of an earlier request."""
    labels = sorted(set(labels))
    request_hash = hashlib.sha256(json.dumps([event.pk, labels, coupon]).encode()).hexdigest()
    try:
        return _create_hold(customer, event, labels, coupon, idempotency_key, request_hash)
    except IntegrityError:
        # Same key at the same moment for different rows: no shared row lock, so the unique index decided.
        replay = _find_replay(customer, idempotency_key, request_hash)
        if replay is None:
            raise
        return replay, False


@transaction.atomic
def _create_hold(customer, event, labels, coupon, idempotency_key, request_hash) -> tuple[Booking, bool]:
    seats = list(Seat.objects.filter(event=event, label__in=labels).select_related("row__section"))
    row_ids = {seat.row_id for seat in seats}
    lock_rows(row_ids)

    # Everything below runs after the lock, so it sees what the previous request committed.
    # The time is read here too: waiting for the lock must not shorten or backdate the hold.
    now = clock.now()
    if replay := _find_replay(customer, idempotency_key, request_hash):
        return replay, False

    violations = _find_violations(event, labels, seats, row_ids, now)
    if violations:
        raise HoldRejected(violations)

    released = release_expired_holds([seat.pk for seat in seats], now)
    quote = quote_seats(event, seats, coupon, now)
    booking = Booking.objects.create(
        customer=customer,
        event=event,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        coupon_code=coupon,
        held_at=now,
        expires_at=now + timedelta(minutes=event.hold_minutes),
        gross_poisha=quote.gross,
        early_bird_poisha=quote.early_bird,
        subtotal_poisha=quote.subtotal,
        discount_poisha=quote.discount,
        discount_code=quote.discount_code,
        service_fee_poisha=quote.service_fee,
        vat_poisha=quote.vat,
        payable_poisha=quote.payable,
    )
    by_label = {seat.label: seat for seat in seats}
    BookingSeat.objects.bulk_create(
        BookingSeat(
            booking=booking,
            seat=by_label[priced.label],
            section=by_label[priced.label].row.section,
            price_poisha=priced.price,
            early_bird_poisha=priced.early_bird,
            net_poisha=priced.net,
        )
        for priced in quote.seats
    )
    publish_seats(event.pk, {*(seat.pk for seat in seats), *released})
    return booking, True


def preview(event: Event, labels: Sequence[str], coupon: str) -> tuple[list[dict], pricing.Quote | None]:
    """What a hold would answer right now. No locks and no promise: create_hold checks again."""
    labels = sorted(set(labels))
    now = clock.now()
    seats = list(Seat.objects.filter(event=event, label__in=labels).select_related("row__section"))
    violations = _find_violations(event, labels, seats, {seat.row_id for seat in seats}, now)
    return [asdict(v) for v in violations], quote_seats(event, seats, coupon, now) if seats else None


def find_best_seats(event: Event, section_id: int, count: int) -> list[str]:
    """The best `count` free seats next to each other in a section, or an empty list."""
    rows, taken = _section(event, section_id, clock.now())
    best = seat_rules.best_together(rows, taken, count, allow_pair_split=False)
    if not best and event.allow_pair_split:
        best = seat_rules.best_together(rows, taken, count, allow_pair_split=True)
    return best


def _section(event: Event, section_id: int, now: datetime) -> tuple[list[list[str]], set[str]]:
    """The rows of a section, front first, and its taken seats. Read without a lock."""
    rows = defaultdict(list)
    seats = Seat.objects.filter(event=event, row__section=section_id)
    for row_id, label in seats.order_by("row__position", "number").values_list("row_id", "label"):
        rows[row_id].append(label)
    taken = BookingSeat.objects.filter(occupied(now), section=section_id)
    return list(rows.values()), set(taken.values_list("seat__label", flat=True))


@transaction.atomic
def release_hold(booking: Booking) -> None:
    """The customer gives the seats back before the time is over."""
    lock_rows(booking.seats.values_list("seat__row_id", flat=True))
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    if booking.status != Booking.Status.HELD:
        raise CancelRejected("These seats are no longer reserved for you.")
    publish_seats(booking.event_id, expire(booking))


def _find_replay(customer, idempotency_key: str, request_hash: str) -> Booking | None:
    booking = Booking.objects.filter(customer=customer, idempotency_key=idempotency_key).first()
    if booking and booking.request_hash != request_hash:
        raise IdempotencyKeyReused
    return booking


def _find_violations(event, labels, seats, row_ids, now) -> list[Violation]:
    violations = []
    if now >= event.starts_at:
        violations.append(Violation("EVENT_STARTED", [], "This event has already started."))

    unknown = sorted(set(labels) - {seat.label for seat in seats})
    if unknown:
        violations.append(Violation("UNKNOWN_SEAT", unknown, f"No such seat: {', '.join(unknown)}."))

    limit = event.max_seats_per_booking
    if len(labels) > limit:
        violations.append(Violation("MAX_SEATS", list(labels), f"You can book at most {limit} seats at a time."))

    taken = set(
        BookingSeat.objects.filter(occupied(now), seat__row__in=row_ids).values_list("seat__label", flat=True)
    )
    ordered = sorted(seats, key=lambda s: (s.row.position, s.number))
    already_taken = [seat.label for seat in ordered if seat.label in taken]
    if already_taken:
        violations.append(
            Violation("SEAT_TAKEN", already_taken, f"No longer available: {', '.join(already_taken)}.")
        )

    rows = defaultdict(list)
    for row_id, label in (
        Seat.objects.filter(row__in=row_ids).order_by("row__position", "number").values_list("row_id", "label")
    ):
        rows[row_id].append(label)
    selected = set(labels)
    section_of = {seat.row_id: seat.row.section_id for seat in seats}
    better_seat: dict[int, str | None] = {}  # by section, for selections that split a free pair
    lonely, advice = [], "Take it too, or move your seats by one."
    for row_id, row in rows.items():
        strict = seat_rules.new_lonely_seats(row, taken, selected, allow_pair_split=False)
        if event.allow_pair_split and strict:
            relaxed = seat_rules.new_lonely_seats(row, taken, selected, allow_pair_split=True)
            if strict != relaxed:
                # Decision D2: a pair may be split only when the section has no other seat for one person.
                # The other rows are not locked. Two holds in the same instant can split a pair too many,
                # which costs a better seat plan but never sells a seat twice.
                section = section_of[row_id]
                if section not in better_seat:
                    better_seat[section] = seat_rules.single_seat_without_harm(
                        *_section(event, section, now), selected
                    )
                if better_seat[section] is None:
                    strict = relaxed
                else:
                    advice = f"Take it too, or choose another single seat, for example {better_seat[section]}."
        lonely += strict
    if lonely:
        violations.append(
            Violation("LONELY_SEAT", lonely, f"This would leave a single free seat: {', '.join(lonely)}. {advice}")
        )
    return violations


def quote_seats(event: Event, seats: Sequence[Seat], coupon: str, at: datetime) -> pricing.Quote:
    """Load the rules of this event from the database and hand them to the pure price function."""
    return pricing.price_booking(
        [
            pricing.SeatPrice(s.label, s.row.position, s.number, s.row.section_id, s.row.section.price_poisha)
            for s in seats
        ],
        [
            pricing.PromotionRule(
                code=p.code,
                per_seat=p.kind == Promotion.Kind.SEAT,
                rate_bps=p.rate_bps,
                priority=p.priority,
                section_ids=frozenset(section.pk for section in p.sections.all()),
                coupon_code=p.coupon_code,
                min_seats=p.min_seats,
                min_subtotal=p.min_subtotal_poisha,
                cap=p.cap_poisha,
                ends_at=p.ends_at,
            )
            for p in event.promotions.prefetch_related("sections")
        ],
        coupon,
        at,
        fees=pricing.FeeRules(
            event.service_fee_bps, event.service_fee_min_poisha, event.service_fee_max_poisha, event.vat_bps
        ),
    )


@transaction.atomic
def cancel_seats(booking: Booking, labels: Sequence[str]) -> Booking:
    """Cancel some or all seats of a paid booking and put them back on sale."""
    lock_rows(booking.seats.values_list("seat__row_id", flat=True))
    booking = Booking.objects.select_for_update(of=["self"]).select_related("event").get(pk=booking.pk)
    now = clock.now()
    if booking.status != Booking.Status.PAID:
        raise CancelRejected("Only a paid booking can be cancelled.")

    active = {s.seat.label: s for s in booking.seats.filter(active=True).select_related("seat")}
    not_active = sorted(set(labels) - set(active))
    if not_active:
        raise CancelRejected(f"Not an active seat of this booking: {', '.join(not_active)}.")

    event = booking.event
    tiers = list(event.refund_tiers.values_list("min_hours_before", "rate_bps"))
    rate = pricing.refund_rate_bps(tiers, event.starts_at, now)
    cancelled = [active[label] for label in sorted(set(labels))]
    SeatRefund.objects.bulk_create(
        SeatRefund(
            booking_seat=s, rate_bps=rate, amount_poisha=pricing.percent(s.net_poisha, rate), created_at=now
        )
        for s in cancelled
    )
    BookingSeat.objects.filter(pk__in=[s.pk for s in cancelled]).update(active=False)
    if len(cancelled) == len(active):
        booking.transition(Booking.Status.CANCELLED)
        booking.save(update_fields=["status"])
    publish_seats(event.pk, [s.seat_id for s in cancelled])
    return booking
