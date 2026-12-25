# Answers

Every number comes from our own code. This command prints them all:

```bash
docker compose run --rm api python manage.py answers
```

It creates its own copy of the Appendix A venue and the Appendix B bookings, sends them through the real hold and payment code at the given times, and rolls everything back. The test `test_answers_command_prints_every_answer_and_leaves_no_trace` runs it too.

## Q1. Payable of each booking

| Booking | Gross | Early bird | Discount | Service fee | VAT | Payable (BDT) |
|---|---|---|---|---|---|---|
| B1 | 7,000.00 | 0.00 | 0.00 | 150.00 | 357.50 | 7,508 |
| B2 | 9,000.00 | 1,080.00 | 633.60 (group) | 150.00 | 371.82 | 7,808 |
| B3 | 3,825.00 | 459.00 | 0.00 | 84.15 | 172.51 | 3,623 |
| B4 | 3,825.00 | 0.00 | 0.00 | 95.63 | 196.03 | 4,117 |
| B5 | 8,025.00 | 0.00 | 642.00 (group) | 150.00 | 376.65 | 7,910 |
| B6 | 21,000.00 | 0.00 | 1,680.00 (group) | 150.00 | 973.50 | 20,444 |
| **Total** | | | | | | **51,410** |

## Q2. Revenue per business day in Asia/Dhaka

| Day | Bookings | Revenue (BDT) |
|---|---|---|
| 2026-12-30 | B1 | 7,508 |
| 2026-12-31 | B2, B3 | 11,431 |
| 2027-01-01 | B4 | 4,117 |
| 2027-01-10 | B5, B6 | 28,354 |

The days in between have no sales.

B2, B4 and B5 would land on the wrong day with UTC dates. Dhaka is 6 hours ahead, so a payment from 18:00 UTC onwards already belongs to the next day in Dhaka.

| Booking | Day in Dhaka | Day in UTC |
|---|---|---|
| B2 | 2026-12-31, 00:15 | 2026-12-30 |
| B4 | 2027-01-01, 00:00 | 2026-12-31 |
| B5 | 2027-01-10, 00:00 | 2027-01-09 |

## Q3. B5 step by step

1. Gross: 3 x 2,250 + 1 x 1,275 = 8,025.00.
2. Early bird: 0.00, it ended on 1 January. Subtotal 8,025.00.
3. Group, 4 seats: 8% x 8,025.00 = 642.00. No rounding needed.
4. Subtotal - discount = 7,383.00.
5. Service fee: 2.5% x 7,383.00 = 184.575, which rounds to 184.58. The maximum is 150.00, so the fee is 150.00.
6. VAT: 5% x (7,383.00 + 150.00) = 5% x 7,533.00 = 376.65. No rounding needed.
7. Payable: 7,383.00 + 150.00 + 376.65 = 7,909.65, rounded half-up to 7,910.

STAGE15 does not apply because it is valid before 10 January 2027, 00:00 in Dhaka. B5 was held at 2027-01-09T18:00:00Z, which is exactly 10 January, 00:00:00 in Dhaka. One second earlier the coupon would still have been valid. The subtotal is not the reason: 8,025 is above the 5,000 minimum.

## Q4. B2 cancels C-3 and C-4

The refund is **1,821.60 BDT**.

The cancellation is at 19:00:01 on 12 January in Dhaka. The event starts on 15 January at 19:00:00, so 2 days, 23:59:59 are left. That is one second less than 72 hours, so the 50% tier applies.

Each seat costs 2,250.00 - 270.00 early bird = 1,980.00. The group discount of 633.60 is split over four equal seats, 158.40 each. The net price is 1,821.60 per seat, and 50% of it is 910.80. Two seats give 1,821.60.

## Q5. Occupancy after Q4

| Section | Sold | Seats | Occupancy |
|---|---|---|---|
| VIP | 8 | 20 | 40.00% |
| GOLD | 5 | 48 | 10.42% |
| SILVER | 7 | 90 | 7.78% |

## Q6. Fewest sold seats before no single seat can be booked

**4 seats.** For example C-1, C-4, C-7 and C-10, sold in this order:

```text
seat   1 2 3 4 5 6 7 8 9 10 11 12
       X _ _ X _ _ X _ _ X  _  _
```

When is a row stuck? Look at each group of free seats that stand together:

- A group of 1 can be booked, because that seat was alone already.
- A group of 3 or more can be booked at its end. At least 2 seats stay together.
- A group of 2 is stuck. Taking either seat leaves the other one alone.

So a stuck row has only groups of 2. With s sold seats there are at most s + 1 groups between and around them. That gives at most 2 x (s + 1) free seats, and all 12 seats must be covered: s + 2(s + 1) >= 12, so s >= 10/3. The smallest whole number is 4.

The command also proves it by trying: it follows every possible order of single sales in a 12-seat row, fewest seats first, and the first dead end it meets has 4 sold seats.

## Q7. Signature of the second example

```text
122db64ebf4ce33508c07469890222bfa31bc97269f8592d17cc77e9f5589b88
```
