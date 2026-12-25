"""TC-08 to TC-13, straight on the pure functions. No database."""

import random

import pytest

from bookings.pricing import (
    FeeRules, PromotionRule, SeatPrice, percent, price_booking, refund_rate_bps, split_discount,
)
from tests.conftest import BEFORE_NEW_YEAR, NEW_YEAR, dhaka

VIP, GOLD, SILVER = 1, 2, 3
PRICES = {VIP: 350_000, GOLD: 225_000, SILVER: 127_500}
ROWS = {**dict.fromkeys("AB", VIP), **dict.fromkeys("CDEF", GOLD), **dict.fromkeys("GHJKLM", SILVER)}
FEES = FeeRules(service_rate_bps=250, service_min=4_000, service_max=15_000, vat_bps=500)
PROMOTIONS = [
    PromotionRule("P1", True, 1200, 0, section_ids=frozenset({GOLD, SILVER}), ends_at=NEW_YEAR),
    PromotionRule("P2", False, 800, 1, min_seats=4),
    PromotionRule(
        "P3", False, 1500, 2, coupon_code="STAGE15", min_subtotal=500_000, cap=60_000,
        ends_at=dhaka("2027-01-10 00:00:00"),
    ),
]
X = ["C-1", "C-2", "G-1", "G-2", "G-3"]
Y = [f"A-{n}" for n in range(1, 7)]
Z = ["H-1", "H-2", "H-3", "H-4"]


def quote(labels, at, coupon="STAGE15", promotions=PROMOTIONS):
    seats = []
    for label in labels:
        row, number = label.split("-")
        seats.append(SeatPrice(label, "ABCDEFGHJKLM".index(row), int(number), ROWS[row], PRICES[ROWS[row]]))
    return price_booking(seats, promotions, coupon, at, fees=FEES)


def test_tc08_coupon_beats_group():
    q = quote(X, BEFORE_NEW_YEAR)
    assert (q.gross, q.early_bird, q.subtotal) == (832_500, 99_900, 732_600)
    assert (q.discount, q.discount_code) == (60_000, "P3")
    assert percent(q.subtotal, 800) == 58_608
    assert (q.service_fee, q.vat, q.payable) == (15_000, 34_380, 722_000)


def test_tc09_one_second_later_the_early_bird_is_over_and_group_wins():
    q = quote(X, NEW_YEAR)
    assert (q.early_bird, q.subtotal) == (0, 832_500)
    assert (q.discount, q.discount_code) == (66_600, "P2")
    assert (q.service_fee, q.vat, q.payable) == (15_000, 39_045, 819_900)


def test_tc10_vip_group():
    q = quote(Y, NEW_YEAR)
    assert (q.discount, q.discount_code, q.vat, q.payable) == (168_000, "P2", 97_350, 2_044_400)


def test_tc11_subtotal_too_low_for_the_coupon():
    q = quote(Z, BEFORE_NEW_YEAR)
    assert (q.subtotal, q.discount, q.discount_code) == (448_800, 35_904, "P2")
    assert (q.service_fee, q.vat, q.payable) == (10_322, 21_161, 444_400)


def test_tc12_net_prices_add_up_exactly():
    q = quote(list(reversed(X)), BEFORE_NEW_YEAR)
    assert [(s.label, s.net) for s in q.seats] == [
        ("C-1", 181_783), ("C-2", 181_784), ("G-1", 103_011), ("G-2", 103_011), ("G-3", 103_011),
    ]
    assert sum(s.net for s in q.seats) == 672_600


@pytest.mark.parametrize(
    ("at", "rate", "refunds"),
    [("2027-01-12 19:00:00", 9000, [163_605, 92_710]), ("2027-01-12 19:00:01", 5000, [90_892, 51_506])],
)
def test_tc13_refund_tiers(at, rate, refunds):
    starts_at = dhaka("2027-01-15 19:00:00")
    assert refund_rate_bps([(72, 9000), (24, 5000)], starts_at, dhaka(at)) == rate
    assert [percent(net, rate) for net in (181_783, 103_011)] == refunds


@pytest.mark.parametrize(("at", "rate"), [("2027-01-14 19:00:00", 5000), ("2027-01-14 19:00:01", 0)])
def test_refund_is_zero_inside_the_last_24_hours(at, rate):
    assert refund_rate_bps([(72, 9000), (24, 5000)], dhaka("2027-01-15 19:00:00"), dhaka(at)) == rate


def test_coupon_ends_exactly_at_its_end_time():
    assert quote(X[:3], dhaka("2027-01-09 23:59:59")).discount_code == "P3"
    assert quote(X[:3], dhaka("2027-01-10 00:00:00")).discount_code == ""


def test_a_tie_goes_to_group():
    same = [PromotionRule("P3", False, 800, 2, coupon_code="STAGE15"), PromotionRule("P2", False, 800, 1)]
    assert quote(X, NEW_YEAR, promotions=same).discount_code == "P2"


def test_service_fee_minimum():
    assert quote(["G-1"], NEW_YEAR, coupon="").service_fee == 4_000


def test_percent_rounds_half_up():
    assert [percent(amount, 5000) for amount in (1, 2, 3)] == [1, 1, 2]


def test_shares_always_add_up():
    rng = random.Random(1)
    for _ in range(500):
        prices = [rng.randint(1, 400_000) for _ in range(rng.randint(1, 6))]
        discount = rng.randint(0, sum(prices))
        shares = split_discount(discount, prices)
        assert sum(shares) == discount
        assert all(0 <= share <= price for share, price in zip(shares, prices))
