# Decisions

## D1. How is a double sale impossible? What did you reject?

When two people try to book the same seat, for example C-1, at the same time, we lock the whole row of seats (row C) using `lock_rows` in `bookings/services.py`. This makes sure one transaction finishes before another can proceed in the same row. We also have a unique index called `seat_sold_once` as the final protection against duplicate sales. I rejected `SERIALIZABLE` because it can turn every conflict into an error that requires additional retry handling.

## D2. Two free seats side by side, one customer. Block or allow?

I changed this rule because I wanted to avoid wasting seats and make more seats available for customers. If someone books one seat of a free pair, the other seat is left alone, and it becomes difficult for other customers to find seats together. So, we only allow splitting a pair when there is no other single seat available in the same section. This helps maintain better seat availability while still allowing customers to book. The weak point is that the other rows are not locked, so two bookings in the same instant can split one pair too many, but a seat is never sold twice.

## D3. Payment one minute after the hold ended

If the customer pays after the hold expires but the seats are still available, we accept the payment and complete the booking. But if somebody else has already bought those seats, we cannot take them away from the new owner. In that case, we mark the payment as `refund_due` and show the customer a message saying, "Your payment arrived too late." The organizer can also see this situation on the dashboard, so the payment can be handled properly.

## D4. Booking states and transitions

We need clear booking states so that a booking cannot randomly change from one status to another. A booking can move from `held` to `paid` or `expired`, and an expired booking can become paid if the payment arrives late and the seats are still free. A paid booking becomes `cancelled` when all its seats are cancelled. Once a booking is cancelled, it should never become paid again, because its seats are back on sale and may belong to somebody else. The `Booking.transition()` method checks these rules under a lock, and the database also ensures that a paid booking must have a payment time.

## D5. Seat map design, and one idea you dropped

I rejected the light design because I wanted a more suitable visual experience for the booking page, with clear seat availability and less distraction. I also rejected the "Hold 1 seat for 8 minutes" button because holding a seat should happen as part of the actual booking process, not as a separate action that might confuse customers. On mobile, I wanted customers to see one section at a time instead of a crowded seat map. The "Find seats together" option makes it easier to find suitable seats, while the price and booking button stay visible at the bottom.

## D6. A browser misses 20 messages

If the internet connection drops for 30 seconds, the browser might miss some seat updates from the server. To handle this, every event has a version number, so the browser can identify whether it has missed any updates. After every reconnect it reloads the full seat map. While it is connected, it also asks the server for the latest version every 5 seconds. If there is a version gap or the server reports a newer version, the browser reloads the full map again to make sure everything is up to date.

## D7. 20,000 people in one minute

I would first cache the seat map in Redis for one second because seat map reads are the first thing that will become a bottleneck. Instead of every request hitting the database, multiple users can get the same cached seat map. After that, I would read the version number from Redis, because every open page asks for it every 5 seconds. Then I would add more API processes with PgBouncer, and group seat update messages so that fewer messages are sent. Finally, I would introduce a waiting room to control traffic when too many people arrive at the same time.

# Checkpoints

## C1. Why is locking only the requested seats wrong?

If one customer tries to book E-1 and E-2 while another customer tries to book E-4 and E-5, both transactions can pass because they are locking different seats. But this can leave E-3 as a single empty seat between two booked pairs. That is exactly what we want to avoid. So instead of locking only the requested seats, we lock the whole row E and check the rule after we have the lock. This makes the decision consistent for everyone booking in that row.

## C2. Float money, and TC-11 by hand

We should not store money using normal floating-point numbers because some decimal values, like 0.1, cannot be represented exactly in binary. For example, adding 0.1 and 0.2 might give an unexpected result instead of exactly 0.3. That can create problems when calculating ticket prices, fees, and VAT. So we store all money as whole numbers of poisha (1 BDT = 100 poisha) and round half-up after every percentage step.

TC-11 by hand:

- Subtotal minus discount: 4,488.00 - 359.04 = 4,128.96
- Service fee: 2.5% of 4,128.96 = 103.224, rounded to 103.22
- VAT: 5% of (4,128.96 + 103.22) = 5% of 4,232.18 = 211.609, rounded to 211.61

## C3. Crash after the payment is saved

If the server crashes immediately after saving a successful payment, the customer might not receive the ticket even though the payment was completed. In that situation, the payment gateway can send the same event again because it did not receive our response. When we receive it again, we check the payment status and see that it is already succeeded, so we return HTTP 200 and queue the ticket generation again. We also have a background sweeper that runs every minute to find successful payments that still need ticket generation. This way, the customer can still receive the ticket even if the server crashes at the wrong moment.

## C4. Why is page 5,000 slow, and what did you do?

Page 5,000 is slow because traditional `OFFSET` pagination has to skip a huge number of records before showing the requested page. In this case, it needs to walk through around 124,975 records, which creates unnecessary database work. Instead, I used cursor-based pagination, where we continue from the last booking the user has already seen. This means the database only needs to look at the next few records instead of skipping thousands of previous records. As a result, PostgreSQL reads 4 blocks of data instead of 4,014.
