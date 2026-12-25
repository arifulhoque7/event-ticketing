# Code review of Appendix D

**Verdict: do not merge.** The code can sell a seat twice, lose real payments and leak the whole database. Line numbers count from the first line of the snippet (`@api_view(["POST"])` is line 1). The most serious problems come first.

### 1. SQL injection in the report (lines 29 to 32, security)

`date` from the URL goes straight into the SQL text. `?date=2027-01-01' UNION SELECT id FROM accounts_user --` runs as part of the query, and other payloads can read any table.

**Fix:** parse the value as a date first, then pass it as a parameter: `cur.execute("... WHERE event_id = %s AND ...", [event_id, day])`, or use the ORM.

### 2. Two customers can hold the same seat (lines 6 to 8, concurrency)

The check and the insert are separate steps. A and B both ask for C-1, both see "no hold", and both create one. No constraint stops the second row.

**Fix:** lock the seat rows inside a transaction, check again after the lock, and add a unique index on the active seat as the last guard.

### 3. Real webhooks are rejected, and the gateway is told "ok" (lines 17 to 19 and 24, correctness)

The signature is checked against `json.dumps(body)`, not against the bytes that arrived. The gateway sends `{"event_id":"evt_1001",...}` without spaces; `json.dumps` writes `{"event_id": "evt_1001", ...}` with spaces. The signatures differ, so the payment is skipped. Line 24 still answers 200, so the gateway never sends it again. The customer has paid and gets nothing.

The timestamp is missing from the signed text as well, so no signature made the way Appendix C describes can ever match.

**Fix:** sign `{timestamp}.{request.body}` and answer 401 when the signature is wrong.

### 4. Everybody can read every sales report (lines 27 and 28, security)

The code has no permission check, and Django REST framework allows everybody unless the project says otherwise. Any visitor who changes `event_id` in the URL gets customer emails, seats and amounts of any event.

**Fix:** require the organizer role and load the event with `organizer=request.user`. Answer 404 for somebody else's event.

### 5. The customer comes from the request body (line 3, security)

`{"user_id": 7, "seats": [...]}` creates a hold in the name of user 7. Anyone can block seats for others.

**Fix:** require sign-in and use `request.user`.

### 6. A late "failed" event cancels a paid booking (line 21, correctness)

The status is overwritten with whatever arrives last. `payment.succeeded` arrives, tickets go out, then a delayed `payment.failed` for the same payment sets the booking to FAILED. Every other event type, such as `payment.refunded`, also becomes FAILED.

**Fix:** a small state machine. Success is final, and unknown types are stored and ignored.

### 7. The paid amount is never checked (lines 20 to 22, correctness)

A webhook with `"amount": 1` marks a booking of 7,220 BDT as paid.

**Fix:** compare the amount with the payable. If they differ, do not confirm, and show the payment to the organizer.

### 8. A late payment takes seats that belong to somebody else (line 21, correctness)

The hold of A ends, B buys the seats, then A's payment arrives. A's booking becomes PAID too, and two customers have tickets for one seat.

**Fix:** when the hold is over, check under the lock that the seats are still free. If not, mark the payment for refund.

### 9. Part of a selection stays held after an error (lines 5 to 10, correctness)

The loop saves seat by seat without a transaction. For C-1, C-2, C-3 with C-3 taken, the customer sees "Seat taken" while C-1 and C-2 stay blocked for 8 minutes. The live map already shows them as held.

**Fix:** one transaction for the whole selection, and send the live messages only after the commit.

### 10. Tickets are sent for failed payments and sent again for every repeat (line 23, correctness)

`send_ticket_email` runs after the `if`/`else`, so a failed payment gets a ticket email too. A webhook that arrives three times sends three emails. If the mail server is down, the exception makes the webhook fail after the status was saved.

**Fix:** queue a background job after the commit, only when the booking has just become paid, and make the job safe to run twice.

### 11. An old webhook can be replayed forever (lines 18 and 19, security)

No timestamp is checked. Whoever gets hold of one signed request, for example from a log file, can send it again months later.

**Fix:** include the timestamp in the signature and refuse anything more than 5 minutes away from the server time.

### 12. Parallel webhooks overwrite each other (lines 20 to 22, concurrency)

The booking is read, changed and saved without a lock, and `save()` writes every column. Two webhooks at the same moment, or a webhook and a cancellation, both read the old row, and the last save wins.

**Fix:** `select_for_update()` inside a transaction, and `save(update_fields=[...])`.

### 13. The booking rules are missing (line 4, correctness)

There is no limit of 6 seats and no lonely-seat rule. The seats are not filtered by `event_id`, so a request to event 1 can hold seats of event 2. Seat ids that do not exist are ignored silently: a request for four seats can hold three, and a request without any valid seat succeeds with a total of 0.

**Fix:** filter by event, compare the number of seats found with the number requested, and check all rules before saving.

### 14. The price is wrong, and it uses float (lines 11 and 12, correctness)

The total ignores the early bird price, the group discount, the coupon and the service fee. For the booking in TC-08 it returns 8,741.25; the right amount is 7,220. Float is also the wrong type for money: `round(2.675, 2)` gives 2.67, not 2.68.

**Fix:** integer poisha and one price function. Save the price with the booking.

### 15. The report puts sales on the wrong day and counts unpaid bookings (line 32, correctness)

`created_at::date` uses the time zone of the database connection, which is UTC in a standard Django setup. A booking at 00:15 on 31 December in Dhaka is reported on 30 December. There is no filter on the status, so expired and failed bookings appear as sales.

**Fix:** use the day in the event's time zone, the payment time, and only paid bookings.

### 16. The number of queries grows with the bookings (lines 35 to 38, performance)

Each booking loads its user, its seats, and one more query for each seat. A day with 2,000 bookings of 3 seats needs about 10,000 queries. The response has no paging either.

**Fix:** `select_related("user")`, `prefetch_related("seats__seat")` and pages.

### 17. A taken seat is reported as success (line 7, correctness)

`Response({"error": ...})` has status 200. A client that checks the status code continues to the payment. The message does not say which seat is taken.

**Fix:** answer 409 with the list of taken seats.

### 18. A double click is treated as two requests (lines 1 to 12, correctness)

The second click finds the customer's own hold and answers "Seat taken", although the first click succeeded.

**Fix:** accept an `Idempotency-Key`, unique per customer, and return the same hold for the same key.

### 19. The signature comparison leaks timing (line 19, security)

`==` stops at the first different character, so the response time tells an attacker something about the correct signature. A missing header raises `KeyError` and answers 500.

**Fix:** `hmac.compare_digest` and `request.headers.get("X-Signature", "")`.
