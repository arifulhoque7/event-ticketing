import { useEffect, useState } from "react";
import { Navigate, useNavigate } from "react-router";
import { type BookingDetail, errorText, post } from "../api";
import { dateTime, minutesSeconds, seatList } from "../format";
import { useLoad, useServerNow } from "../hooks";
import { syncServerClock } from "../serverClock";
import { Notice, PriceBreakdown } from "../ui";

export function CheckoutPage({ id }: { id: number }) {
  // The webhook decides when a booking is paid, so this page keeps asking the server.
  const { data: booking, error, reload } = useLoad<BookingDetail>(`/bookings/${id}`, 2_000);
  const now = useServerNow();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    if (booking) syncServerClock(booking.server_time);
  }, [booking]);

  if (!booking)
    return error ? <Notice kind="error" text={error} action="Try again" onAction={reload} /> : <p className="page">Loading your hold…</p>;
  if (booking.status === "paid" || booking.status === "cancelled") return <Navigate to={`/bookings/${id}`} replace />;

  const labels = booking.seats.map((seat) => seat.label);
  const left = Date.parse(booking.expires_at) - now;
  const expired = booking.status === "expired" || left <= 0;
  const payment = booking.payments.at(-1);
  const refundDue = booking.payments.some((p) => p.status === "refund_due");
  const backToMap = () => navigate(`/events/${booking.event.id}`, { state: { seats: refundDue ? [] : labels } });

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setProblem("");
    try {
      await action();
    } catch (failure) {
      setProblem(errorText(failure));
      setBusy(false);
    }
  };
  const pay = () =>
    run(async () => {
      const { pay_url } = await post<{ pay_url: string }>(`/bookings/${id}/payments`);
      window.location.assign(pay_url);
    });
  const release = () =>
    run(async () => {
      await post(`/bookings/${id}/release`);
      backToMap();
    });

  return (
    <div className="page narrow">
      <h1>{expired ? "Your hold has ended" : "Checkout"}</h1>
      <p>
        {booking.event.name}, {dateTime(booking.event.starts_at, booking.event.timezone)}
        <br />
        Seats {seatList(labels)}
      </p>

      {expired ? (
        <>
          {refundDue ? (
            <Notice
              kind="error"
              text="Your payment arrived after the hold ended, and somebody else has these seats now. You did not get tickets. The full amount is marked for refund."
            />
          ) : (
            <Notice
              kind="info"
              text={
                payment?.status === "pending"
                  ? "The time for these seats is over. If you have already paid, stay on this page: you get the seats if they are still free, or a full refund if not."
                  : "The time for these seats is over and you have not paid. They are on sale again."
              }
            />
          )}
          <button className="primary" onClick={backToMap}>
            {refundDue ? "Choose other seats" : "Try the same seats again"}
          </button>
        </>
      ) : (
        <>
          <p className={left < 60_000 ? "countdown soon" : "countdown"} role="timer">
            <strong>{minutesSeconds(left)}</strong> left to pay
          </p>
          {payment?.status === "failed" && <Notice kind="error" text="The payment failed and no money was taken. Your seats are still yours until the time is over, so you can try again." />}
          {payment?.status === "amount_mismatch" && <Notice kind="error" text="The amount we received does not match the price. The organizer is checking it, so please do not pay again." />}
          {payment?.status === "pending" && <Notice kind="info" text="Waiting for the payment result. This page updates by itself." />}
          <PriceBreakdown price={booking.price} coupon={booking.coupon} />
          {problem && <Notice kind="error" text={problem} />}
          <div className="actions">
            <button className="primary" onClick={pay} disabled={busy || payment?.status === "amount_mismatch"}>
              {payment?.status === "pending" ? "Go to the payment page" : "Pay now"}
            </button>
            <button className="plain" onClick={release} disabled={busy}>
              Change seats
            </button>
          </div>
        </>
      )}
      {error && <Notice kind="error" text={error} />}
    </div>
  );
}
