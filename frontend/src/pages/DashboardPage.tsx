import { useEffect, useState } from "react";
import { type BookingRow, type EventInfo, type PaymentProblem, type Summary } from "../api";
import { dateTime, money } from "../format";
import { useLoad } from "../hooks";
import { Button } from "../components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../components/ui/card";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { NativeSelect, NativeSelectOption } from "../components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../components/ui/table";
import { Loading, LoadError, Notice, Page, STATUS, StatusBadge } from "../ui";

/** Today in the event's time zone, moved by some days, as yyyy-mm-dd. */
function day(timeZone: string, move: number): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone }).format(Date.now() + move * 86_400_000);
}

export function DashboardPage({ id }: { id: number }) {
  const { data, error, reload } = useLoad<{ events: EventInfo[] }>("/events");
  if (error) return <LoadError error={error} retry={reload} />;
  if (!data) return <Loading what="the dashboard" />;
  const event = data.events.find((e) => e.id === id);
  if (event) return <Dashboard event={event} />;
  return (
    <Page>
      <Notice kind="error" text="This is not one of your events." />
    </Page>
  );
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

  const count = days.reduce((sum, d) => sum + d.bookings, 0);

  return (
    <Page width="max-w-6xl">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <h1>{event.name}</h1>
        <div className="flex flex-wrap gap-3">
          <div className="grid gap-1.5">
            <Label htmlFor="first">From</Label>
            <Input id="first" type="date" className="w-38 bg-card" value={first} onChange={(e) => setFirst(e.target.value)} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="last">To</Label>
            <Input id="last" type="date" className="w-38 bg-card" value={last} onChange={(e) => setLast(e.target.value)} />
          </div>
        </div>
      </div>
      {!ordered && <Notice kind="error" text="Choose a first day that is not after the last day." />}
      {summary.error && <Notice kind="error" text={summary.error} action="Try again" onAction={summary.reload} />}
      {problems.error && <Notice kind="error" text={problems.error} action="Try again" onAction={problems.reload} />}

      {problems.data && problems.data.problems.length > 0 && (
        <Card className="border-l-4 border-l-destructive">
          <CardHeader>
            <CardTitle>
              <h2>Payments that need you</h2>
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="grid gap-3">
              {problems.data.problems.map((p) => (
                <li key={p.ref} className="wrap-anywhere">
                  <strong>
                    {p.status === "refund_due" ? "Refund" : "Check"} {p.amount_bdt.toLocaleString("en-US")} BDT
                  </strong>{" "}
                  for {p.customer}, booking {p.booking}
                  <br />
                  {p.problem} <span className="text-muted-foreground">{p.ref}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      {summary.data && ordered && (
        <div className="grid items-start gap-5 lg:grid-cols-[3fr_2fr]">
          <Card>
            <CardHeader>
              <CardTitle>
                <h2>Revenue per day</h2>
              </CardTitle>
              <CardDescription>
                <strong className="text-foreground">{money(total)}</strong> from {count} bookings. Days follow {event.timezone} time.
              </CardDescription>
            </CardHeader>
            <CardContent className="max-h-112 overflow-y-auto" tabIndex={0} role="region" aria-label="Revenue per day">
              <Table className="tabular-nums">
                <TableHeader>
                  <TableRow>
                    <TableHead scope="col">Day</TableHead>
                    <TableHead scope="col">Bookings</TableHead>
                    <TableHead scope="col">Revenue</TableHead>
                    <TableCell aria-hidden="true" className="w-1/3 max-sm:hidden" />
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {days.map((d) => (
                    <TableRow key={d.date} className={d.bookings ? "" : "text-muted-foreground"}>
                      <TableHead scope="row" className="font-medium text-inherit">
                        {d.date}
                      </TableHead>
                      <TableCell>{d.bookings}</TableCell>
                      <TableCell>{money(d.revenue_poisha)}</TableCell>
                      <TableCell aria-hidden="true" className="max-sm:hidden">
                        <span className="block h-3 rounded-r-sm bg-marigold" style={{ width: `${(100 * d.revenue_poisha) / best}%` }} />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>
                <h2>Seats sold per section</h2>
              </CardTitle>
              <CardDescription>
                Refunds paid in this period: <strong className="text-foreground">{money(summary.data.refunds_poisha)}</strong>
              </CardDescription>
            </CardHeader>
            <CardContent>
              <ul className="grid gap-4">
                {summary.data.sections.map((s) => (
                  <li key={s.name} className="grid gap-1.5">
                    <div className="flex justify-between gap-3 tabular-nums">
                      <strong>{s.name}</strong>
                      <span>
                        {s.sold} of {s.seats} seats, {s.occupancy_percent}%
                      </span>
                    </div>
                    <div aria-hidden="true" className="h-2.5 overflow-hidden rounded-full bg-muted">
                      <div className="h-full bg-primary" style={{ width: `${s.occupancy_percent}%` }} />
                    </div>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        </div>
      )}
      {ordered && <BookingList base={base} range={range} timeZone={event.timezone} />}
    </Page>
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
    <Card>
      <CardHeader>
        <CardTitle>
          <h2>Bookings</h2>
        </CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4">
        <div className="flex flex-wrap gap-3">
          <div className="grid gap-1.5">
            <Label htmlFor="email">Customer email</Label>
            <Input id="email" type="search" className="w-64 max-w-full" value={typed} onChange={(e) => setTyped(e.target.value)} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="status">Status</Label>
            <NativeSelect id="status" value={status} onChange={(e) => setStatus(e.target.value)}>
              <NativeSelectOption value="">All</NativeSelectOption>
              {Object.entries(STATUS).map(([value, { name }]) => (
                <NativeSelectOption key={value} value={value}>
                  {name}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </div>
        </div>
        {error && <Notice kind="error" text={error} action="Try again" onAction={reload} />}
        {!data && !error && <p role="status">Loading bookings…</p>}
        {data?.bookings.length === 0 && <p>No bookings match. Change the dates or the filters.</p>}
        {data && data.bookings.length > 0 && (
          <Table label="Booking list" className="tabular-nums">
            <TableHeader>
              <TableRow>
                {["Booking", "Customer", "Seats", "Status", "Created", "Payable"].map((name) => (
                  <TableHead key={name} scope="col">
                    {name}
                  </TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.bookings.map((b) => (
                <TableRow key={b.id}>
                  <TableHead scope="row">{b.id}</TableHead>
                  <TableCell>{b.email}</TableCell>
                  <TableCell>{b.seats.join(", ")}</TableCell>
                  <TableCell>
                    <StatusBadge status={b.status} />
                  </TableCell>
                  <TableCell>{dateTime(b.held_at, timeZone)}</TableCell>
                  <TableCell>{money(b.payable_poisha)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
        <div className="flex gap-2">
          <Button variant="outline" disabled={cursors.length === 0} onClick={() => setCursors((old) => old.slice(0, -1))}>
            Newer
          </Button>
          <Button
            variant="outline"
            disabled={!data?.next_before}
            onClick={() => data?.next_before && setCursors((old) => [...old, data.next_before as number])}
          >
            Older
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
