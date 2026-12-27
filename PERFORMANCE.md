# Performance of the organizer reports

## Try it

```bash
docker compose exec api python manage.py create_big_event   # 200,000 paid bookings, under a minute here
docker compose exec api python manage.py measure_reports    # fails if a request takes more than 300 ms
```

The big event has 653,960 seats, 200,000 paid bookings with 500,000 seats, 20,000 customers and 6,458 refunds. Its sale runs over 100 days and includes one day without sales. It is a past event, so customers do not see it in their list.

## Result

Measured inside the `api` container, through the whole Django request, on an Apple Silicon laptop with other programs running (load average about 10 on 10 cores). Median and slowest of 9 requests.

| Request | Median | Slowest | SQL queries |
|---|---|---|---|
| Summary, all 106 days | 88 ms | 126 ms | 7 |
| Summary, one week | 12 ms | 15 ms | 7 |
| Booking list, page 1, 25 rows | 7 ms | 9 ms | 7 |
| Booking list, page 1, 100 rows | 14 ms | 25 ms | 7 |
| Booking list, page 5,000 | 7 ms | 12 ms | 8 |
| Booking list, first week of the sale | 5 ms | 25 ms | 7 |
| Search for one customer | 6 ms | 12 ms | 7 |
| Search for a common name, 2,500 customers | 5 ms | 8 ms | 7 |
| Search that finds nobody | 3 ms | 5 ms | 4 |

These numbers are from 25 December. I ran it four more times on 27 December, while other programs used all processor cores (load average about 12 on 10 cores). The medians of the summary for all days were 97 to 140 ms. Single requests took longer: the slowest summary took 684 ms, and in two of the four runs one summary request was above 300 ms. So the limit holds with a free processor, but not for every single request on an overloaded computer.

The number of queries is the same for 10 and for 100 rows. Every page after the first needs one more, to look up where the previous page ended. A test checks this (`test_tc22_big_event_and_a_fixed_number_of_queries`).

Before the changes the summary took 289 ms on the same laptop with less load, with 300 ms as the slowest of 3. That is the limit itself, with no room for a slower computer.

## The slowest query: sold seats per section

### Before: 204 ms, 15,520 pages

```sql
SELECT row.section_id, COUNT(booking_seat.id)
FROM bookings_bookingseat booking_seat
JOIN bookings_booking booking ON booking.id = booking_seat.booking_id
JOIN catalog_seat seat ON seat.id = booking_seat.seat_id
JOIN catalog_row row ON row.id = seat.row_id
WHERE booking_seat.active AND booking.event_id = 3 AND booking.status = 'paid'
  AND booking.paid_at >= '2026-09-01 00:00+06' AND booking.paid_at < '2026-12-16 00:00+06'
GROUP BY row.section_id
```

```text
Finalize GroupAggregate (actual time=198.315..203.820 rows=6 loops=1)
  Buffers: shared hit=13843 read=1677, temp read=4706 written=4764
  ->  Gather Merge (actual time=198.310..203.814 rows=18 loops=1)
        ->  Partial HashAggregate (actual time=195.456..195.490 rows=6 loops=3)
              ->  Hash Join (actual time=115.622..182.556 rows=164514 loops=3)
                    Hash Cond: (catalog_seat.row_id = catalog_row.id)
                    ->  Parallel Hash Join (actual time=112.676..157.711 rows=164514 loops=3)
                          Hash Cond: (bookings_bookingseat.seat_id = catalog_seat.id)
                          ->  Parallel Hash Join (actual time=19.280..55.181 rows=164514 loops=3)
                                Hash Cond: (bookings_bookingseat.booking_id = bookings_booking.id)
                                ->  Parallel Seq Scan on bookings_bookingseat (actual time=0.036..11.572 rows=164522 loops=3)
                                ->  Parallel Hash (actual time=19.069..19.070 rows=66667 loops=3)
                                      ->  Parallel Seq Scan on bookings_booking (actual time=0.011..9.483 rows=66667 loops=3)
                          ->  Parallel Hash (actual time=40.584..40.585 rows=218052 loops=3)
                                Buckets: 262144  Batches: 8  Memory Usage: 5920kB
                                ->  Parallel Seq Scan on catalog_seat (actual time=0.021..17.245 rows=218052 loops=3)
                    ->  Hash (actual time=2.901..2.902 rows=16366 loops=3)
                          ->  Seq Scan on catalog_row (actual time=0.013..1.119 rows=16366 loops=3)
Execution Time: 203.993 ms
```

The query reads all 654,000 seats of the venue only to learn in which section a sold seat is. `Batches: 8` and `temp written` show that this join did not fit into memory and went to disk. Another query of the same report counted the seats of each section again on every request: 180 ms.

### After: 51 ms under load, 1,288 pages

```sql
SELECT booking_seat.section_id, COUNT(*)
FROM bookings_bookingseat booking_seat
JOIN catalog_section section ON section.id = booking_seat.section_id
WHERE booking_seat.active AND section.event_id = 3
  AND booking_seat.sold_at >= '2026-09-01 00:00+06' AND booking_seat.sold_at < '2026-12-16 00:00+06'
GROUP BY booking_seat.section_id
```

```text
Finalize GroupAggregate (actual time=49.099..51.474 rows=6 loops=1)
  Buffers: shared hit=1288
  ->  Gather Merge (actual time=49.096..51.469 rows=18 loops=1)
        ->  Partial HashAggregate (actual time=47.214..47.216 rows=6 loops=3)
              ->  Hash Join (actual time=0.102..31.663 rows=164514 loops=3)
                    Hash Cond: (bookings_bookingseat.section_id = catalog_section.id)
                    ->  Parallel Index Only Scan using seat_sales on bookings_bookingseat (actual time=0.014..13.571 rows=164514 loops=3)
                          Index Cond: ((sold_at >= ...) AND (sold_at < ...))
                          Heap Fetches: 0
                    ->  Hash (actual time=0.041..0.042 rows=6 loops=3)
                          ->  Seq Scan on catalog_section (actual time=0.038..0.039 rows=6 loops=3)
Execution Time: 51.528 ms
```

The two plans were taken at different times, so I also ran the old and the new way in turns, 11 times each, in the same minute. This compares both section queries together: 264 ms before, 24 ms after (medians), with the same numbers in every run.

## What changed

1. **A sold seat knows its section and its sale time.** `section` and `sold_at` are stored on `bookings_bookingseat`. The section never changes, like the price. The sale time is written in the same transaction as the payment. The report no longer needs three joins.
2. **A section knows its number of seats.** `load_venue` writes `seat_count` once. The seats of a venue do not change afterwards.
3. **Partial index `seat_sales`** on `(section, sold_at)`, only for active sold seats. PostgreSQL answers from the index alone (`Heap Fetches: 0`).
4. **Partial index `booking_sales`** on `(event, paid_at)`, which also contains the amount. Revenue per day reads 1,433 pages, down from 4,489.
5. **Index `booking_list`** on `(event, held_at, id)`. It serves the date filter, the order and the paging of the booking list at once.
6. **`random_page_cost = 1.1`** for PostgreSQL. The default of 4 is for spinning disks and made the planner prefer full scans over these indexes.
7. **Email search on the plain column.** The first version searched `upper(email)`. PostgreSQL has no statistics for that expression, so it always expected very few matches, and a common name took up to 264 ms under load. Emails are stored in lower case, which the database now enforces, and the search compares the column itself: 8 ms at most.

The price of this: three more columns and three more indexes that every sale has to keep up to date. One index went away, because `booking_list` also covers searches by event.

## Page 5,000

`OFFSET 124975 LIMIT 25` has to walk over 124,975 rows before it can return the first one, even with the right index. The list asks for "25 bookings older than the last one I saw", and the index jumps to that place.

| Page 5,000 | Pages read | Time |
|---|---|---|
| `OFFSET` | 4,014 | 15.4 ms |
| Cursor | 4 | 0.03 ms |

Both return the same 25 bookings. The cost of `OFFSET` grows with the page number, the cost of the cursor does not. In return there is no button for "go to page 5,000", only "Newer" and "Older".

## Limits

- The summary still reads one index entry per paid booking in the range. With 10 times the data it would pass 300 ms. The next step would be a table with totals per event, day and section.
- The email search reads all customers, about 5 ms for 20,000. With a million customers it would need a trigram index (`pg_trgm`).
