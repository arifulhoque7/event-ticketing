import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { ApiError, type Booking, errorText, get, post, type Preview } from "../api";
import { dateTime, minutesSeconds, money, seatList } from "../format";
import { useLiveSeats, useServerNow } from "../hooks";
import { currentState } from "../liveSeats";
import { Legend, SeatGrid } from "../SeatGrid";
import { Notice, PriceBreakdown } from "../ui";

// crypto.randomUUID only exists on https and localhost; this also works on a phone in the local network
const newKey = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");

export function SeatMapPage({ id }: { id: number }) {
  const { status, map, seats } = useLiveSeats(id);
  const now = useServerNow();
  const navigate = useNavigate();
  const wanted = (useLocation().state as { seats?: string[] } | null)?.seats ?? [];

  const [selected, setSelected] = useState<string[]>(wanted);
  const [coupon, setCoupon] = useState("");
  const [sectionId, setSectionId] = useState<number | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewError, setPreviewError] = useState("");
  const [lost, setLost] = useState("");
  const [error, setError] = useState("");
  const [holding, setHolding] = useState(false);
  const holdKey = useRef(newKey());

  // Somebody else took a selected seat: say which one and keep the others.
  const gone = map && !holding ? selected.filter((label) => currentState(seats.get(label), now) !== "free") : [];
  const goneKey = gone.join();
  useEffect(() => {
    if (!goneKey) return;
    const labels = goneKey.split(",");
    setSelected((old) => old.filter((label) => !labels.includes(label)));
    setLost(`${seatList(labels)} ${labels.length > 1 ? "were" : "was"} just taken by somebody else.`);
  }, [goneKey]);

  // A new selection is a new request. The same selection keeps its key, so a retry cannot hold twice.
  const request = JSON.stringify({ seats: selected, coupon: coupon.trim() });
  useEffect(() => {
    holdKey.current = newKey();
    setError("");
  }, [request]);

  // Price and seat rules always come from the server. A change in the same row can change the answer too.
  // Changes elsewhere must not ask again: in a busy sale the answer would never arrive.
  const rowStates = (map?.sections ?? [])
    .flatMap((s) => s.rows)
    .filter((row) => row.seats.some((seat) => selected.includes(seat.label)))
    .flatMap((row) => row.seats.map((seat) => currentState(seats.get(seat.label), now)))
    .join();
  useEffect(() => {
    setPreview(null);
    setPreviewError("");
  }, [request]);
  useEffect(() => {
    if (selected.length === 0 || holding) return;
    let current = true;
    const timer = setTimeout(() => {
      post<Preview>(`/events/${id}/preview`, JSON.parse(request)).then(
        (answer) => {
          if (!current) return;
          setPreview(answer);
          setPreviewError("");
        },
        (problem: unknown) => current && setPreviewError(errorText(problem)),
      );
    }, 200);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [id, request, rowStates, holding, selected.length]);

  const free = useMemo(() => {
    const count = new Map<number, number>();
    for (const section of map?.sections ?? [])
      count.set(
        section.id,
        section.rows.flatMap((r) => r.seats).filter((s) => currentState(seats.get(s.label), now) === "free").length,
      );
    return count;
  }, [map, seats, now]);

  if (status === "failed")
    return <Notice kind="error" text="This event is not available to you." action="See all events" onAction={() => navigate("/")} />;
  if (!map)
    return (
      <div className="page" aria-busy="true">
        <p>Loading the seat map…</p>
        <div className="grid-ghost" aria-hidden="true" />
      </div>
    );

  const { event } = map;
  const section = map.sections.find((s) => s.id === sectionId) ?? map.sections[0];
  const started = Date.parse(event.starts_at) <= now;
  const soldOut = [...free.values()].every((n) => n === 0);
  const myHold = map.my_hold && Date.parse(map.my_hold.expires_at) > now ? map.my_hold : null;
  const violations = preview?.violations ?? [];

  const toggle = (label: string) => {
    setLost("");
    setSelected((old) => (old.includes(label) ? old.filter((l) => l !== label) : [...old, label]));
  };

  const findTogether = async (count: number) => {
    if (!section) return;
    setLost("");
    try {
      const { seats: found } = await get<{ seats: string[] }>(`/events/${id}/best-seats?section=${section.id}&count=${count}`);
      if (found.length) {
        setSelected(found);
        // On a phone the row is wider than the screen.
        document.querySelector(`[data-seat="${CSS.escape(found[0]!)}"]`)?.scrollIntoView({ block: "nearest", inline: "center" });
      } else setLost(`${section.name} has no ${count} free seats together. Try another section or fewer seats.`);
    } catch (problem) {
      setLost(errorText(problem));
    }
  };

  const hold = async () => {
    setHolding(true);
    setError("");
    setLost("");
    try {
      const booking = await post<Booking>("/holds", { event: id, ...JSON.parse(request) }, { "Idempotency-Key": holdKey.current });
      navigate(`/checkout/${booking.id}`);
    } catch (problem) {
      setHolding(false);
      if (problem instanceof ApiError && problem.taken.length) {
        setSelected((old) => old.filter((label) => !problem.taken.includes(label)));
        setLost(`${seatList(problem.taken)} ${problem.taken.length > 1 ? "were" : "was"} just taken by somebody else.`);
      } else if (problem instanceof ApiError && problem.violations.length) {
        setPreview((old) => ({ price: old?.price ?? null, violations: problem.violations }));
      } else {
        setError(errorText(problem));
      }
    }
  };

  return (
    <div className="hall">
      <header className="hall-head">
        <h1>{event.name}</h1>
        <p>
          {dateTime(event.starts_at, event.timezone)}
          {map.promotions.map((p) => (
            <span key={p.name} className="promo">
              {p.name}: {p.rate_bps / 100}% off{p.sections.length > 0 && ` ${seatList(p.sections)}`}
              {p.min_seats > 1 && ` for ${p.min_seats} or more seats`}
              {p.ends_at && ` until ${dateTime(p.ends_at, event.timezone)}`}
            </span>
          ))}
        </p>
      </header>

      <div className="hall-map">
        <div className="live" role="status">
          {status === "reconnecting" && (
            <Notice kind="info" text="Connection lost. The map may be out of date; it corrects itself when you are back online." />
          )}
        </div>
        {myHold && (
          <Notice
            kind="info"
            text={`You already hold seats for ${minutesSeconds(Date.parse(myHold.expires_at) - now)} more.`}
            action="Go to checkout"
            onAction={() => navigate(`/checkout/${myHold.booking}`)}
          />
        )}
        {started && <Notice kind="info" text="This event has started. Seats are no longer for sale." />}
        {soldOut && !started && <Notice kind="info" text="Every seat is taken right now. Seats on hold may come back within minutes." />}

        <div className="sections" role="group" aria-label="Sections">
          {map.sections.map((s) => (
            <button
              key={s.id}
              className="section-tab"
              aria-pressed={s.id === section?.id}
              onClick={() => {
                setSectionId(s.id);
                document.getElementById(`section-${s.id}`)?.scrollIntoView({ block: "nearest" });
              }}
            >
              <strong>{s.name}</strong>
              <span>{money(s.price_poisha)}</span>
              <span>{free.get(s.id)} free</span>
            </button>
          ))}
        </div>

        {section && (
          <div className="together" role="group" aria-label={`Find seats together in ${section.name}`}>
            <span>Find seats together in {section.name}</span>
            <div>
              {Array.from({ length: event.max_seats }, (_, i) => i + 1).map((n) => (
                <button key={n} onClick={() => findTogether(n)} disabled={started} aria-label={`${n} together in ${section.name}`}>
                  {n}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="stage" aria-hidden="true">
          Stage
        </div>
        {map.sections.map((s) => (
          <section key={s.id} id={`section-${s.id}`} className={s.id === section?.id ? "block current" : "block"}>
            <h2>
              {s.name} <small>{money(s.price_poisha)}</small>
            </h2>
            <SeatGrid
              section={s}
              onToggle={toggle}
              stateOf={(label) => (selected.includes(label) ? "selected" : currentState(seats.get(label), now))}
            />
          </section>
        ))}
        <Legend />
      </div>

      <aside className="tray" aria-label="Your selection">
        <h2>Your seats</h2>
        <div aria-live="polite">{lost && <Notice kind="error" text={lost + (selected.length && lost.includes("taken") ? " Your other seats are still selected." : "")} />}</div>
        {selected.length === 0 ? (
          <p className="empty">Tap a free seat, or let us find seats together. Up to {event.max_seats} per booking.</p>
        ) : (
          <>
            <ul className="chips">
              {selected.map((label) => (
                <li key={label}>
                  <button onClick={() => toggle(label)} aria-label={`Remove seat ${label}`}>
                    {label} <span aria-hidden="true">×</span>
                  </button>
                </li>
              ))}
            </ul>
            {violations.map((v) => (
              <Notice key={v.rule} kind="error" text={v.message} />
            ))}
            {previewError && <Notice kind="error" text={previewError} />}
            <details className="more">
              <summary>
                <span>Price details and coupon</span>
                <strong>{preview?.price ? money(preview.price.payable_poisha) : "…"}</strong>
              </summary>
              <label>
                Coupon code
                <input
                  value={coupon}
                  maxLength={40}
                  autoComplete="off"
                  autoCapitalize="characters"
                  onChange={(e) => setCoupon(e.target.value.toUpperCase())}
                />
              </label>
              {preview?.price && <PriceBreakdown price={preview.price} coupon={coupon.trim()} />}
            </details>
            {error && <Notice kind="error" text={error} />}
            <button className="primary" onClick={hold} disabled={holding || started || violations.length > 0}>
              {holding ? "Holding…" : `Hold ${selected.length} ${selected.length > 1 ? "seats" : "seat"} for ${event.hold_minutes} minutes`}
            </button>
          </>
        )}
        <p className="hint">
          <Link to="/bookings">My bookings</Link>
        </p>
      </aside>
    </div>
  );
}
