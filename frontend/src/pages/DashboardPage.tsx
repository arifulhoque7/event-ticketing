import { useEffect, useState } from "react";
import { type BookingRow, type EventInfo, type PaymentProblem, type Summary } from "../api";
import { dateTime, money } from "../format";
import { useLoad } from "../hooks";
import { Notice } from "../ui";
import { STATUS } from "./BookingPage";

/** Today in the event's time zone, moved by some days, as yyyy-mm-dd. */
function day(timeZone: string, move: number): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone }).format(Date.now() + move * 86_400_000);
}

export function DashboardPage({ id }: { id: number }) {
  const { data, error, reload } = useLoad<{ events: EventInfo[] }>("/events");
  if (error) return <Notice kind="error" text={error} action="Try again" onAction={reload} />;
  if (!data) return <p className="page">Loading the dashboard…</p>;
  const event = data.events.find((e) => e.id === id);
  return event ? <Dashboard event={event} /> : <Notice kind="error" text="This is not one of your events." />;
}

function Dashboard({ event }: { event: EventInfo }) {
  const [first, setFirst] = useState(() => day(event.timezone, -13));
  const [last, setLast] = useState(() => day(event.timezone, 0));
  const ordered = first !== "" && last !== "" && first <= last;
  const range = `first=${first}&last=${last}`;
  const base = `/organizer/events/${event.id}`;
  const summary = useLoad<Summary>(ordered ? `${base}/summary?${range}` : null);
  const problems = useLoad<{ problems: PaymentProblem[] }>(`${base}/payment-problems`);
  const days = summary.data?.days ?? [];
  const best = Math.max(1, ...days.map((d) => d.revenue_poisha));
  const total = days.reduce((sum, d) => sum + d.revenue_poisha, 0);

  return (
    <div className="page wide">
      <h1>{event.name}</h1>
      <div className="filters">
        <label>
          From
          <input type="date" value={first} onChange={(e) => setFirst(e.target.value)} />
        </label>
        <label>
          To
          <input type="date" value={last} onChange={(e) => setLast(e.target.value)} />
        </label>
        <p className="hint">Days follow {event.timezone} time.</p>
      </div>
      {!ordered && <Notice kind="error" text="Choose a first day that is not after the last day." />}
      {summary.error && <Notice kind="error" text={summary.error} action="Try again" onAction={summary.reload} />}
      {problems.error && <Notice kind="error" text={problems.error} action="Try again" onAction={problems.reload} />}

      {problems.data && problems.data.problems.length > 0 && (
        <section>
          <h2>Payments that need you</h2>
          <ul className="problems">
            {problems.data.problems.map((p) => (
              <li key={p.ref}>
                <strong>
                  {p.status === "refund_due" ? "Refund" : "Check"} {p.amount_bdt.toLocaleString("en-US")} BDT
                </strong>{" "}
                for {p.customer}, booking {p.booking}
                <br />
                {p.problem} <small>{p.ref}</small>
              </li>
            ))}
          </ul>
        </section>
      )}

      {summary.data && ordered && (
        <div className="report">
          <section>
            <h2>Revenue per day</h2>
            <p>
              {money(total)} from {days.reduce((sum, d) => sum + d.bookings, 0)} bookings. Refunds paid in this period:{" "}
              {money(summary.data.refunds_poisha)}.
            </p>
            <table className="days">
              <thead>
                <tr>
                  <th scope="col">Day</th>
                  <th scope="col">Bookings</th>
                  <th scope="col">Revenue</th>
                  <td aria-hidden="true" />
                </tr>
              </thead>
              <tbody>
                {days.map((d) => (
                  <tr key={d.date} className={d.bookings ? "" : "quiet"}>
                    <th scope="row">{d.date}</th>
                    <td>{d.bookings}</td>
                    <td>{money(d.revenue_poisha)}</td>
                    <td className="bar" aria-hidden="true">
                      <span style={{ width: `${(100 * d.revenue_poisha) / best}%` }} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
          <section>
            <h2>Seats sold per section</h2>
            <table>
              <thead>
                <tr>
                  <th scope="col">Section</th>
                  <th scope="col">Sold</th>
                  <th scope="col">Seats</th>
                  <th scope="col">Occupancy</th>
                </tr>
              </thead>
              <tbody>
                {summary.data.sections.map((s) => (
                  <tr key={s.name}>
                    <th scope="row">{s.name}</th>
                    <td>{s.sold}</td>
                    <td>{s.seats}</td>
                    <td>{s.occupancy_percent}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </div>
      )}
      {ordered && <BookingList base={base} range={range} timeZone={event.timezone} />}
    </div>
  );
}

function BookingList({ base, range, timeZone }: { base: string; range: string; timeZone: string }) {
  const [typed, setTyped] = useState("");
  const [email, setEmail] = useState("");
  const [status, setStatus] = useState("");
  const [cursors, setCursors] = useState<number[]>([]); // one per page we moved past, so "Newer" can go back

  useEffect(() => {
    const timer = setTimeout(() => setEmail(typed.trim()), 300);
    return () => clearTimeout(timer);
  }, [typed]);
  useEffect(() => setCursors([]), [range, email, status]);

  const before = cursors.at(-1);
  const query = new URLSearchParams({ email, status, ...(before ? { before: String(before) } : {}) });
  const { data, error, reload } = useLoad<{ bookings: BookingRow[]; next_before: number | null }>(
    `${base}/bookings?${range}&${query}`,
  );

  return (
    <section>
      <h2>Bookings</h2>
      <div className="filters">
        <label>
          Customer email
          <input type="search" value={typed} onChange={(e) => setTyped(e.target.value)} />
        </label>
        <label>
          Status
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All</option>
            {Object.entries(STATUS).map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        </label>
      </div>
      {error && <Notice kind="error" text={error} action="Try again" onAction={reload} />}
      {!data && !error && <p>Loading bookings…</p>}
      {data?.bookings.length === 0 && <p>No bookings match. Change the dates or the filters.</p>}
      {data && data.bookings.length > 0 && (
        <div className="scroll" role="region" aria-label="Booking list" tabIndex={0}>
          <table>
            <thead>
              <tr>
                <th scope="col">Booking</th>
                <th scope="col">Customer</th>
                <th scope="col">Seats</th>
                <th scope="col">Status</th>
                <th scope="col">Created</th>
                <th scope="col">Payable</th>
              </tr>
            </thead>
            <tbody>
              {data.bookings.map((b) => (
                <tr key={b.id}>
                  <th scope="row">{b.id}</th>
                  <td>{b.email}</td>
                  <td>{b.seats.join(", ")}</td>
                  <td>
                    <span className={`badge ${b.status}`}>{STATUS[b.status]}</span>
                  </td>
                  <td>{dateTime(b.held_at, timeZone)}</td>
                  <td>{money(b.payable_poisha)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="actions">
        <button className="plain" disabled={cursors.length === 0} onClick={() => setCursors((old) => old.slice(0, -1))}>
          Newer
        </button>
        <button
          className="plain"
          disabled={!data?.next_before}
          onClick={() => data?.next_before && setCursors((old) => [...old, data.next_before as number])}
        >
          Older
        </button>
      </div>
    </section>
  );
}
