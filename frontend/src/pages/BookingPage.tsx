import { useState } from "react";
import { Link, Navigate } from "react-router";
import { type Booking, type BookingDetail, errorText, post } from "../api";
import { dateTime, money, seatList } from "../format";
import { useLoad } from "../hooks";
import { Notice, PriceBreakdown } from "../ui";

export const STATUS: Record<Booking["status"], string> = {
  held: "On hold",
  expired: "Expired",
  paid: "Paid",
  cancelled: "Cancelled",
};

export function BookingsPage() {
  const { data, error, reload } = useLoad<{ bookings: Booking[] }>("/bookings");
  if (error) return <Notice kind="error" text={error} action="Try again" onAction={reload} />;
  if (!data) return <p className="page">Loading your bookings…</p>;
  return (
    <div className="page">
      <h1>My bookings</h1>
      {data.bookings.length === 0 && (
        <p>
          You have no bookings yet. <Link to="/">Choose an event</Link>
        </p>
      )}
      <ul className="events">
        {data.bookings.map((b) => (
          <li key={b.id}>
            <Link to={b.status === "held" || b.status === "expired" ? `/checkout/${b.id}` : `/bookings/${b.id}`}>
              <strong>{b.event.name}</strong>
              <span>
                {b.seats.map((s) => s.label).join(", ")}, {money(b.price.payable_poisha)}
              </span>
              <span className={`badge ${b.status}`}>{STATUS[b.status]}</span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function BookingPage({ id }: { id: number }) {
  const [waiting, setWaiting] = useState(true);
  const { data: booking, error, reload } = useLoad<BookingDetail>(`/bookings/${id}`, waiting ? 2_000 : 0);
  const [chosen, setChosen] = useState<string[]>([]);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [done, setDone] = useState("");

  if (!booking)
    return error ? <Notice kind="error" text={error} action="Try again" onAction={reload} /> : <p className="page">Loading your booking…</p>;
  if (booking.status === "held" || booking.status === "expired") return <Navigate to={`/checkout/${id}`} replace />;

  const active = booking.seats.filter((s) => s.refund_poisha === null);
  const ticketsMissing = active.some((s) => !s.ticket);
  if (waiting !== ticketsMissing) setWaiting(ticketsMissing); // poll only until the tickets are there

  const percent = booking.refund_rate_bps / 100;
  const toggle = (label: string) => {
    setConfirming(false);
    setChosen((old) => (old.includes(label) ? old.filter((l) => l !== label) : [...old, label]));
  };
  const cancel = async () => {
    setBusy(true);
    setProblem("");
    try {
      const after = await post<Booking>(`/bookings/${id}/cancel`, { seats: chosen });
      setDone(`Cancelled ${seatList(chosen)}. Refund: ${money(after.refunded_poisha - booking.refunded_poisha)}.`);
      setChosen([]);
      setConfirming(false);
      reload();
    } catch (failure) {
      setProblem(errorText(failure));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page narrow">
      <h1>{booking.event.name}</h1>
      <p>
        {dateTime(booking.event.starts_at, booking.event.timezone)}{" "}
        <span className={`badge ${booking.status}`}>{STATUS[booking.status]}</span>
      </p>
      {done && <Notice kind="good" text={done} />}
      {ticketsMissing && <Notice kind="info" text="Paid. Your tickets are being made and appear here in a moment." />}

      <h2>Tickets</h2>
      <ul className="tickets">
        {booking.seats.map((seat) => {
          const cancelled = seat.refund_poisha !== null;
          return (
            <li key={seat.label} className={cancelled ? "ticket void" : "ticket"}>
              <span className="ticket-seat">{seat.label}</span>
              <span className="ticket-body">
                {cancelled ? (
                  <>Cancelled, {money(seat.refund_poisha ?? 0)} refunded</>
                ) : (
                  <>
                    Paid {money(seat.net_poisha)}
                    <small>{seat.ticket ? `Ticket ${seat.ticket.slice(0, 8)}` : "Ticket on its way"}</small>
                  </>
                )}
              </span>
              {!cancelled && (
                <label className="pick">
                  <input type="checkbox" checked={chosen.includes(seat.label)} onChange={() => toggle(seat.label)} />
                  Cancel<span className="sr"> seat {seat.label}</span>
                </label>
              )}
            </li>
          );
        })}
      </ul>

      {chosen.length > 0 && (
        <div className="cancel-box">
          <p>
            {percent > 0
              ? `You get back ${percent}% of the seat price. The service fee and VAT are not refunded.`
              : "It is too close to the event, so nothing is refunded."}
          </p>
          {confirming ? (
            <div className="actions">
              <button className="danger" onClick={cancel} disabled={busy}>
                {busy ? "Cancelling…" : `Yes, cancel ${seatList(chosen)}`}
              </button>
              <button className="plain" onClick={() => setConfirming(false)} disabled={busy}>
                Keep my seats
              </button>
            </div>
          ) : (
            <button className="danger" onClick={() => setConfirming(true)}>
              Cancel {seatList(chosen)}
            </button>
          )}
        </div>
      )}
      {(problem || error) && <Notice kind="error" text={problem || error} />}

      <h2>Price</h2>
      <PriceBreakdown price={booking.price} coupon={booking.coupon} paid />
      {booking.refunded_poisha > 0 && <p>Refunded so far: {money(booking.refunded_poisha)}</p>}
    </div>
  );
}
