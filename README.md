# Live Event Ticketing Platform

Customers hold seats for a few minutes, pay through a fake gateway and get tickets. Two people can never buy the same seat.

## Run it

```bash
docker compose up --build
```

This starts PostgreSQL, Redis, the API on http://localhost:8000 and the worker, and loads the seed data. No `.env` file is needed on a local machine. For anything else, copy `.env.example` to `.env` and set your own secrets.

| Test account | Email | Password |
|---|---|---|
| Customer | `customer@example.com` | `ticket-demo-2026` |
| Organizer | `organizer@example.com` | `ticket-demo-2026` |

Run all tests:

```bash
docker compose run --rm api pytest
```

Load a different venue: copy `backend/catalog/fixtures/dhaka_winter_concert.json`, change it, and run `python manage.py load_venue <file>` in the `api` container. Sections, rows, prices, limits, fees, promotions and refund tiers all come from that file.

## Architecture

```mermaid
flowchart LR
  Browser -->|REST, session cookie| API[API: Django + DRF]
  API --> DB[(PostgreSQL)]
  API -->|queue| Redis[(Redis)]
  Redis --> Worker[Worker: Celery]
  Worker --> DB
  Browser -->|pay page| Gateway[Fake gateway]
  Gateway -->|queue| Redis
  Worker -->|signed webhook| API
```

PostgreSQL is the only source of truth. Redis carries jobs and counts requests for the rate limits. The fake gateway runs in the same Django process, but it has its own table and reaches bookings only through the signed webhook.

The code has three layers. Views read the request and write the answer. `services.py` files own the transactions and locks. The rules in `seat_rules.py`, `pricing.py` and `signature.py` are pure functions without a database or a clock.

## API

| Request | Who | What |
|---|---|---|
| `GET /auth/me`, `POST /auth/login`, `POST /auth/logout` | anyone | session sign-in; `/auth/me` also sets the CSRF cookie |
| `POST /holds` | customer | hold seats, needs an `Idempotency-Key` header |
| `GET /bookings`, `GET /bookings/{id}` | customer | own bookings |
| `POST /bookings/{id}/payments` | customer | start a payment, returns the pay page |
| `POST /bookings/{id}/cancel` | customer | cancel some or all seats |
| `GET /organizer/events/{id}/payment-problems` | organizer | wrong amounts and refunds to make |
| `POST /webhooks/payment` | gateway | signed payment events |

All amounts in JSON are integer poisha, except the gateway's own `amount`, which is whole BDT.

## Database

```mermaid
erDiagram
  USER ||--o{ EVENT : organizes
  USER ||--o{ BOOKING : makes
  EVENT ||--o{ SECTION : has
  EVENT ||--o{ PROMOTION : has
  EVENT ||--o{ REFUND_TIER : has
  SECTION ||--o{ ROW : has
  ROW ||--o{ SEAT : has
  EVENT ||--o{ BOOKING : receives
  BOOKING ||--|{ BOOKING_SEAT : contains
  SEAT ||--o{ BOOKING_SEAT : "sold as"
  BOOKING_SEAT ||--o| TICKET : gets
  BOOKING_SEAT ||--o| SEAT_REFUND : "refunded by"
  BOOKING ||--o{ PAYMENT : "paid by"
  PAYMENT ||--o{ WEBHOOK_EVENT : receives
```

| Constraint or index | What it stops |
|---|---|
| `seat_sold_once`: unique `seat` where `active` | two bookings on one seat |
| `booking_idempotency_unique`: `customer, idempotency_key` | a double click that makes two holds |
| `booking_paid_once`: unique `booking` where the payment succeeded | paying one booking twice |
| `one_pending_payment_per_booking` | two open payments for one booking |
| one-to-one `ticket` and `seat_refund` to `booking_seat` | a second ticket or refund for the same seat |
| `booking_status_valid`, `booking_paid_at_matches_status` | an unknown status, or "paid" without a payment time |
| `booking_open_holds`: index on `expires_at` where held | a full scan when old holds are cleaned up |

Every write takes its locks in the same order: seat rows by id, bookings by id, payment. That order prevents deadlocks.

## Trade-offs

**Sessions, not JWT.** The browser keeps the session id in an `HttpOnly` cookie, which page scripts cannot read. Signing out ends the session at once. The price is a database read per request, and a CSRF token on every write.

**A hold locks whole seat rows.** The lonely-seat rule depends on the neighbours, so locking only the requested seats is not enough. Two customers in the same row wait for each other for the length of one short transaction.

**Rejected webhooks are only logged.** A webhook with a bad signature changes nothing, so it is not stored. Every correctly signed delivery is stored, repeats included.

## Unfinished

- Part D: seat map, checkout, booking and organizer screens, and the WebSocket
- Part F: the 200,000 booking command, reports and PERFORMANCE.md
- Part G: REVIEW.md
- DECISIONS.md and ANSWERS.md

## Hours spent

To be filled in.
