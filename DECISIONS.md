# Decisions

## D1. How is a double sale impossible? What did you reject?

When two people try to book the same seat, for example C-1, at the same time, we lock the whole row of seats (row C) using `lock_rows` in `bookings/services.py`. One transaction has to finish before another can continue in the same row. There is also a unique index, `seat_sold_once`. It is the last protection if our code has a bug. I rejected `SERIALIZABLE` because it turns a conflict into an error, and then we have to write retry code.

## D2. Two free seats side by side, one customer. Block or allow?

I changed this rule because the first version wasted seats. If someone books one seat of a free pair, the other seat is left alone, and the next couple cannot sit together. So we only allow splitting a pair when there is no other single seat available in the same section. The last seats can still be sold. The weak point: the other rows are not locked, so two bookings in the same instant can split one pair too many. A seat is still never sold twice.

## D3. Payment one minute after the hold ended

If the customer pays after the hold expires but the seats are still available, we accept the payment and complete the booking. But if somebody else has already bought those seats, we cannot take them away from the new owner. In that case, we mark the payment as `refund_due` and show the customer a message saying, "Your payment arrived too late." The organizer sees on the dashboard that a refund is due.

## D4. Booking states and transitions

A booking can move from `held` to `paid` or `expired`, and an expired booking can become paid if the payment arrives late and the seats are still free. A paid booking becomes `cancelled` when all its seats are cancelled. Once a booking is cancelled, it can never become paid again, because its seats are back on sale and may belong to somebody else. The `Booking.transition()` method checks these rules under a lock, and the database refuses a paid booking without a payment time.

## D5. Seat map design, and one idea you dropped

On a phone, customers see one section at a time, because the full map is too crowded. "Find seats together" comes before the map and picks a good group for them, and the price and the booking button stay at the bottom. My first hall was light, and I dropped it because I wanted the free seats to be clear at once, with less distraction around them. I also dropped the button "Hold 1 seat for 8 minutes": holding a seat is part of booking, and as a separate action it might confuse customers. Screenshots are in the [README](README.md#seat-map).

## D6. A browser misses 20 messages

If the internet connection drops for 30 seconds, the browser misses seat updates. Every event has a version number that goes up with each change, so the browser can see that it missed some. After every reconnect it reloads the full seat map. While it is connected, it also asks the server for the latest version every 5 seconds. If there is a version gap or the server reports a newer version, the browser loads the full map again.

## D7. 20,000 people in one minute

I would first cache the seat map in Redis for one second because seat map reads will break first. Then many users get the same copy, and the database is asked once per second. After that, I would read the version number from Redis, because every open page asks for it every 5 seconds. Then I would add more API processes with PgBouncer, and group seat update messages so that fewer messages are sent. A waiting room comes last, for when all of that is still not enough.

# Checkpoints

## C1. Why is locking only the requested seats wrong?

If one customer tries to book E-1 and E-2 while another customer tries to book E-4 and E-5, both transactions can pass because they are locking different seats. But this can leave E-3 as a single empty seat between two booked pairs. So we lock the whole row E and check the rule after we have the lock. The second customer then sees the first booking and is refused.

## C2. Float money, and TC-11 by hand

A float cannot store some decimal values exactly, for example 0.1. In Python, 0.1 + 0.2 gives 0.30000000000000004. With fees and VAT, such an error can push a half poisha to the wrong side when we round. So we store all money as whole numbers of poisha (1 BDT = 100 poisha) and round half-up after every percentage step.

TC-11 by hand:

- Subtotal minus discount: 4,488.00 - 359.04 = 4,128.96
- Service fee: 2.5% of 4,128.96 = 103.224, rounded to 103.22
- VAT: 5% of (4,128.96 + 103.22) = 5% of 4,232.18 = 211.609, rounded to 211.61

## C3. Crash after the payment is saved

If the server crashes immediately after saving a successful payment, the payment is there but the ticket is not. The gateway did not get our answer, so it sends the same event again. When we receive it again, we see that the payment has already succeeded, so we answer 200 and queue the ticket job again. If no second event comes, a background job looks every minute for paid bookings without tickets. The ticket job can run twice, because each seat can have only one ticket.

## C4. Why is page 5,000 slow, and what did you do?

Page 5,000 is slow because `OFFSET` has to walk over 124,975 bookings before it can return the first one, even with an index. I used a cursor: the next page starts after the last booking the user has seen, and the index jumps straight there. PostgreSQL reads 4 blocks of data for page 5,000; with `OFFSET` it reads 4,014. The price is that the list has only "Newer" and "Older", no page numbers.
