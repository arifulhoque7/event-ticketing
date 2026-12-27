# Live Event Ticketing Platform

Customers hold seats for a few minutes, pay through a fake gateway and get tickets. Two people can never buy the same seat.

## Run it

You need Docker with Compose 2.20 or newer (Docker Desktop 4.22 or newer), and nothing else. Tested on macOS with ARM images and with emulated Intel/AMD images. Windows and Linux use the same images.

```bash
docker compose up --build
```

Then open http://localhost:3000. This starts PostgreSQL, Redis, the API, the worker and the web app, and loads the seed data. The API also listens on http://localhost:8000. No `.env` file is needed on a local machine. For anything else, copy `.env.example` to `.env` and set your own secrets.

| Test account | Email | Password |
|---|---|---|
| Customer | `customer@example.com` | `customer@example.com` |
| Organizer | `organizer@example.com` | `organizer@example.com` |

The seed bookings are dated 30 December 2026 to 10 January 2027. Choose those days in the organizer dashboard to see them.

Run all tests, backend and frontend:

```bash
./test.sh
```

The late button of the fake gateway waits 9 minutes. For a quick try, start with `GATEWAY_DELAY_SECONDS=20 docker compose up`.

Load a different venue: copy `backend/catalog/fixtures/dhaka_winter_concert.json`, change it, and run `python manage.py load_venue <file>` in the `api` container. Sections, rows, prices, limits, fees, promotions and refund tiers all come from that file.

If something does not start:

| Problem | Solution |
|---|---|
| "port is already allocated" | put `WEB_PORT=3001` or `API_PORT=8001` into a file named `.env`, and start again |
| You want to open the app from a phone in the same network | put `DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,api,192.168.0.10` into `.env`, with the address of your computer |
| You want to start with fresh data | `docker compose down -v`, then start again |
| `./test.sh` does not run in Windows PowerShell | use Git Bash or WSL, or run the three commands in the file by hand |

## Architecture

```mermaid
flowchart LR
  Browser[Browser: React] -->|page, REST, WebSocket| Web[nginx]
  Web -->|REST and WebSocket, session cookie| API[API: Django, DRF, Channels]
  API --> DB[(PostgreSQL)]
  API -->|queue| Redis[(Redis)]
  Redis --> Worker[Worker: Celery]
  Worker --> DB
  API -->|seat changes| Redis
  Redis -->|seat changes| API
  Browser -->|pay page| Gateway[Fake gateway]
  Gateway -->|queue| Redis
  Worker -->|signed webhook| API
```

PostgreSQL is the only source of truth. Redis carries jobs and seat changes, and counts requests for the rate limits. The fake gateway runs in the same Django process, but it has its own table and reaches bookings only through the signed webhook.

nginx puts the page, the API and the socket on one origin, so the session cookie works without CORS.

The code has three layers. Views read the request and write the answer. `services.py` files own the transactions and locks. The rules in `seat_rules.py`, `pricing.py` and `signature.py` are pure functions without a database or a clock.

## API

| Request | Who | What |
|---|---|---|
| `GET /auth/me`, `POST /auth/login`, `POST /auth/logout` | anyone | session sign-in; `/auth/me` also sets the CSRF cookie |
| `GET /events`, `GET /events/{id}/seat-map` | signed in | events and the full seat map; organizers see only their own |
| `POST /events/{id}/preview` | customer | price and rule check of a selection, holds nothing |
| `GET /events/{id}/best-seats` | customer | the best free seats together in a section |
| `WS /ws/events/{id}` | signed in | seat changes, each with a version number |
| `POST /holds` | customer | hold seats, needs an `Idempotency-Key` header |
| `GET /bookings`, `GET /bookings/{id}` | customer | own bookings |
| `POST /bookings/{id}/payments` | customer | start a payment, returns the pay page |
| `POST /bookings/{id}/release` | customer | give a hold back before it ends |
| `POST /bookings/{id}/cancel` | customer | cancel some or all seats |
| `GET /organizer/events/{id}/payment-problems` | organizer | wrong amounts and refunds to make |
| `GET /organizer/events/{id}/summary` | organizer | revenue per day, seats per section, refunds |
| `GET /organizer/events/{id}/bookings` | organizer | booking list with search, filters and pages |
| `POST /webhooks/payment` | gateway | signed payment events |

In the browser these paths start with `/api`.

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
| `seat_sales`, `booking_sales`, `booking_list`: indexes | slow reports; [PERFORMANCE.md](PERFORMANCE.md) explains them |
| `user_email_lower_case` | two accounts that differ only in upper and lower case |
| `booking_open_holds`: index on `expires_at` where held | a full scan when old holds are cleaned up |

Every write takes its locks in the same order: seat rows by id, bookings by id, payment, event version. That order prevents deadlocks.

Other documents: [DECISIONS.md](DECISIONS.md), [ANSWERS.md](ANSWERS.md), [PERFORMANCE.md](PERFORMANCE.md) and [REVIEW.md](REVIEW.md).

## Seat map

| Phone | Desktop |
|---|---|
| ![Seat map on a phone](docs/seat-map-mobile.png) | ![Seat map on a desktop](docs/seat-map-desktop.png) |

Every seat change raises the event's version by one, in the same transaction. The browser loads the full map again when a number is missing, when a ping answer shows a newer version, and after every reconnect. A held seat carries its end time, so open maps free it at that second without a message.

## Trade-offs

**The last pair may be split, other pairs not.** One customer may take one seat of a free pair only when the same section has no other seat for one person. The other rows are read without a lock, so two holds in the same instant can split a pair too many. No seat is sold twice.

**Sessions, not JWT.** The browser keeps the session id in an `HttpOnly` cookie, which page scripts cannot read. Signing out ends the session at once. The price is a database read per request, and a CSRF token on every write.

**A hold locks whole seat rows.** The lonely-seat rule depends on the neighbours, so locking only the requested seats is not enough. Two customers in the same row wait for each other for the length of one short transaction.

**A missed change reloads the whole map.** Replaying only the missed changes would send less data, but it needs a stored log of changes. The full map of this venue is about 8 KB.

**Changes of one event commit one after another.** Raising the version locks the event row until the commit. That keeps the numbers in order, and it limits how many holds per second one event can take.

**shadcn/ui for the controls, our own code for the hall.** The buttons, cards and dialogs are copied into `frontend/src/components/ui`, so they can be read and changed. shadcn/ui has no seat map, so `SeatGrid.tsx` is ours.

**Rejected webhooks are only logged.** A webhook with a bad signature changes nothing, so it is not stored. Every correctly signed delivery is stored, repeats included.

## Unfinished

- The browser half of TC-21 is tested with a simulated socket. A script with two real browsers passed as well, but it is not part of this repository.
- The report limit of 300 ms can be missed by single requests on an overloaded computer. See [PERFORMANCE.md](PERFORMANCE.md).
- New holds stop while Redis is down, because the rate limit is counted there. Existing bookings are safe in PostgreSQL.
- The organizer sees which payments need a refund, but there is no button to send the money back.
- The bonus items are not done: no GitHub Actions, no live demo, no waiting list.

## Hours spent

About one day in total. I work mostly with PHP, so this includes learning Django first.

## Use of AI

I am a PHP developer and not experienced in Django, so I built this with the help of Claude Code, an AI assistant. It wrote most of the code. I chose the design and the seat rules, and I wrote the decisions with its help.
