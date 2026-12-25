import { useState } from "react";
import { Link, Navigate } from "react-router";
import { type Booking, type BookingDetail, errorText, post } from "../api";
import { dateTime, money, seatList } from "../format";
import { useLoad } from "../hooks";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "../components/ui/alert-dialog";
import { Button } from "../components/ui/button";
import { Card, CardContent } from "../components/ui/card";
import { Checkbox } from "../components/ui/checkbox";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyTitle } from "../components/ui/empty";
import { Label } from "../components/ui/label";
import { Loading, LoadError, Notice, Page, PriceBreakdown, StatusBadge } from "../ui";

export function BookingsPage() {
  const { data, error, reload } = useLoad<{ bookings: Booking[] }>("/bookings");
  if (error) return <LoadError error={error} retry={reload} />;
  if (!data) return <Loading what="your bookings" />;
  return (
    <Page>
      <h1>My bookings</h1>
      {data.bookings.length === 0 && (
        <Empty className="border">
          <EmptyHeader>
            <EmptyTitle>No bookings yet</EmptyTitle>
            <EmptyDescription>Seats you book appear here.</EmptyDescription>
          </EmptyHeader>
          <EmptyContent>
            <Button asChild>
              <Link to="/">Choose an event</Link>
            </Button>
          </EmptyContent>
        </Empty>
      )}
      <ul className="grid gap-3">
        {data.bookings.map((b) => (
          <li key={b.id}>
            <Link
              to={b.status === "held" || b.status === "expired" ? `/checkout/${b.id}` : `/bookings/${b.id}`}
              className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-xl border bg-card p-4 transition-colors hover:border-foreground"
            >
              <span className="grid gap-0.5">
                <strong>{b.event.name}</strong>
                <span className="text-sm text-muted-foreground">
                  {b.seats.map((s) => s.label).join(", ")}, {money(b.price.payable_poisha)}
                </span>
              </span>
              <StatusBadge status={b.status} />
            </Link>
          </li>
        ))}
      </ul>
    </Page>
  );
}

export function BookingPage({ id }: { id: number }) {
  const [waiting, setWaiting] = useState(true);
  const { data: booking, error, reload } = useLoad<BookingDetail>(`/bookings/${id}`, waiting ? 2_000 : 0);
  const [chosen, setChosen] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [done, setDone] = useState("");

  if (!booking)
    return error ? <LoadError error={error} retry={reload} /> : <Loading what="your booking" />;
  if (booking.status === "held" || booking.status === "expired") return <Navigate to={`/checkout/${id}`} replace />;

  const active = booking.seats.filter((s) => s.refund_poisha === null);
  const ticketsMissing = active.some((s) => !s.ticket);
  if (waiting !== ticketsMissing) setWaiting(ticketsMissing); // poll only until the tickets are there

  const percent = booking.refund_rate_bps / 100;
  const toggle = (label: string) => {
    setChosen((old) => (old.includes(label) ? old.filter((l) => l !== label) : [...old, label]));
  };
  const cancel = async () => {
    setBusy(true);
    setProblem("");
    try {
      const after = await post<Booking>(`/bookings/${id}/cancel`, { seats: chosen });
      setDone(`Cancelled ${seatList(chosen)}. Refund: ${money(after.refunded_poisha - booking.refunded_poisha)}.`);
      setChosen([]);
        reload();
    } catch (failure) {
      setProblem(errorText(failure));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Page width="max-w-xl">
      <header>
        <h1>{booking.event.name}</h1>
        <p className="mt-2 flex flex-wrap items-center gap-3">
          {dateTime(booking.event.starts_at, booking.event.timezone)}
          <StatusBadge status={booking.status} />
        </p>
      </header>
      {done && <Notice kind="good" text={done} />}
      {ticketsMissing && <Notice kind="info" text="Paid. Your tickets are being made and appear here in a moment." />}
      {(problem || error) && <Notice kind="error" text={problem || error} />}

      <h2>Tickets</h2>
      <ul className="grid gap-3">
        {booking.seats.map((seat) => {
          const cancelled = seat.refund_poisha !== null;
          return (
            <li
              key={seat.label}
              className={`flex items-stretch overflow-hidden rounded-xl border ${cancelled ? "border-dashed border-input" : "bg-card"}`}
            >
              <span
                className={`grid w-24 shrink-0 place-items-center border-r-2 border-dashed py-5 text-2xl font-extrabold ${
                  cancelled ? "border-input line-through" : "border-foreground bg-marigold"
                }`}
              >
                {seat.label}
              </span>
              <span className="grid flex-1 content-center gap-0.5 px-4 py-2">
                {cancelled ? (
                  <>Cancelled, {money(seat.refund_poisha ?? 0)} refunded</>
                ) : (
                  <>
                    <span className="font-semibold">{money(seat.net_poisha)}</span>
                    <span className="text-sm text-muted-foreground">
                      {seat.ticket ? `Ticket ${seat.ticket.slice(0, 8)}` : "Ticket on its way"}
                    </span>
                  </>
                )}
              </span>
              {!cancelled && (
                <Label className="cursor-pointer gap-2 px-4">
                  <Checkbox className="size-5" checked={chosen.includes(seat.label)} onCheckedChange={() => toggle(seat.label)} />
                  <span>
                    Cancel<span className="sr-only"> seat {seat.label}</span>
                  </span>
                </Label>
              )}
            </li>
          );
        })}
      </ul>

      {chosen.length > 0 && (
        <AlertDialog>
          <AlertDialogTrigger asChild>
            <Button variant="destructive" size="lg" disabled={busy}>
              {busy ? "Cancelling…" : `Cancel ${seatList(chosen)}`}
            </Button>
          </AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Cancel {seatList(chosen)}?</AlertDialogTitle>
              <AlertDialogDescription>
                {percent > 0
                  ? `You get back ${percent}% of the seat price. The service fee and VAT are not refunded.`
                  : "It is too close to the event, so nothing is refunded."}{" "}
                The seats go back on sale at once.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Keep my seats</AlertDialogCancel>
              <AlertDialogAction variant="destructive" onClick={cancel}>
                Yes, cancel {seatList(chosen)}
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      )}

      <Card>
        <CardContent>
          <h2 className="mb-3">Price</h2>
          <PriceBreakdown price={booking.price} coupon={booking.coupon} paid />
          {booking.refunded_poisha > 0 && <p className="mt-3">Refunded so far: {money(booking.refunded_poisha)}</p>}
        </CardContent>
      </Card>
    </Page>
  );
}
