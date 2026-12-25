"""Pricing and refund rules as pure functions: no database, no clock.

All money is integer poisha (1 BDT = 100 poisha). Rates are basis points (1% = 100).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class SeatPrice:
    label: str
    row_position: int
    number: int
    section_id: int
    price: int


@dataclass(frozen=True)
class PromotionRule:
    code: str
    per_seat: bool
    rate_bps: int
    priority: int
    section_ids: frozenset[int] = frozenset()
    coupon_code: str = ""
    min_seats: int = 0
    min_subtotal: int = 0
    cap: int | None = None
    ends_at: datetime | None = None


@dataclass(frozen=True)
class FeeRules:
    service_rate_bps: int
    service_min: int
    service_max: int
    vat_bps: int


@dataclass(frozen=True)
class PricedSeat:
    label: str
    price: int
    early_bird: int
    net: int


@dataclass(frozen=True)
class Quote:
    seats: tuple[PricedSeat, ...]
    gross: int
    early_bird: int
    subtotal: int
    discount: int
    discount_code: str
    service_fee: int
    vat: int
    payable: int


def percent(amount: int, rate_bps: int) -> int:
    """A percentage of a non-negative amount, rounded half-up to a poisha."""
    return (amount * rate_bps + 5_000) // 10_000


def price_booking(
    seats: Sequence[SeatPrice],
    promotions: Sequence[PromotionRule],
    coupon: str,
    at: datetime,
    *,
    fees: FeeRules,
) -> Quote:
    """`fees` is a separate argument because fee rates live in the database, like every other rate."""
    seats = sorted(seats, key=lambda s: (s.row_position, s.number))
    running = [p for p in promotions if p.ends_at is None or at < p.ends_at]

    # 1 and 2: gross, then the per-seat discount
    gross = sum(s.price for s in seats)
    early_birds = [
        max(
            (percent(s.price, p.rate_bps) for p in running if p.per_seat and s.section_id in p.section_ids),
            default=0,
        )
        for s in seats
    ]
    after_early_bird = [s.price - e for s, e in zip(seats, early_birds)]
    subtotal = sum(after_early_bird)

    # 3: one booking discount; the larger wins, and the lower priority number wins a tie
    discount, discount_code = 0, ""
    for p in sorted(running, key=lambda p: p.priority):
        if p.per_seat or len(seats) < p.min_seats or subtotal < p.min_subtotal:
            continue
        if p.coupon_code and p.coupon_code != coupon:
            continue
        amount = percent(subtotal, p.rate_bps)
        if p.cap is not None:
            amount = min(amount, p.cap)
        if amount > discount:
            discount, discount_code = amount, p.code

    # 4 to 6: service fee, VAT, payable
    net_total = subtotal - discount
    service_fee = min(max(percent(net_total, fees.service_rate_bps), fees.service_min), fees.service_max)
    vat = percent(net_total + service_fee, fees.vat_bps)
    payable = (net_total + service_fee + vat + 50) // 100 * 100

    shares = split_discount(discount, after_early_bird)
    return Quote(
        seats=tuple(
            PricedSeat(s.label, s.price, e, price - share)
            for s, e, price, share in zip(seats, early_birds, after_early_bird, shares)
        ),
        gross=gross,
        early_bird=sum(early_birds),
        subtotal=subtotal,
        discount=discount,
        discount_code=discount_code,
        service_fee=service_fee,
        vat=vat,
        payable=payable,
    )


def split_discount(discount: int, prices: Sequence[int]) -> list[int]:
    """Largest remainder method: the shares add up to exactly `discount`. `prices` is in seat order."""
    total = sum(prices)
    if total == 0:
        return [0] * len(prices)
    shares = [discount * price // total for price in prices]
    remainders = [discount * price % total for price in prices]
    left_over = discount - sum(shares)
    # sorted() is stable, so equal remainders keep seat order
    for i in sorted(range(len(prices)), key=lambda i: -remainders[i])[:left_over]:
        shares[i] += 1
    return shares


def refund_rate_bps(tiers: Sequence[tuple[int, int]], starts_at: datetime, at: datetime) -> int:
    """`tiers` holds (minimum hours before the event, rate). The best tier that is reached applies."""
    return max((rate for hours, rate in tiers if starts_at - at >= timedelta(hours=hours)), default=0)
