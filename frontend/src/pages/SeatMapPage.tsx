import { useEffect, useMemo, useRef, useState } from "react";
import { CalendarDays, ChevronDown, Tag, X } from "lucide-react";
import { useLocation, useNavigate } from "react-router";
import { ApiError, type Booking, errorText, get, post, type Preview } from "../api";
import { dateTime, minutesSeconds, money, seatList } from "../format";
import { useConnectionMessage, useLiveSeats, useServerNow } from "../hooks";
import { currentState } from "../liveSeats";
import { Legend, SeatGrid } from "../SeatGrid";
import { Button } from "../components/ui/button";
import { Card, CardContent } from "../components/ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "../components/ui/collapsible";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { Loading, Notice, Page, PriceBreakdown } from "../ui";

// crypto.randomUUID only exists on https and localhost; this also works on a phone in the local network
const newKey = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");

export function SeatMapPage({ id }: { id: number }) {
  const { status, map, seats } = useLiveSeats(id);
  const connection = useConnectionMessage(status);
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

  // A refused selection can become fine when seats in other rows are sold (decision D2): ask again now and then.
  const retry = preview?.violations.length ? Math.floor(now / 5_000) : 0;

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
  }, [id, request, rowStates, holding, selected.length, retry]);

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
    return (
      <Page>
        <Notice kind="error" text="This event is not available to you." action="See all events" onAction={() => navigate("/")} />
      </Page>
    );
  if (!map) return <Loading what="the seat map" />;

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
    <div className="mx-auto max-w-6xl gap-x-8 lg:grid lg:grid-cols-[minmax(0,1fr)_21rem] lg:px-4 lg:pb-10">
      <header className="grid gap-1.5 px-4 py-4 lg:col-span-2 lg:gap-2 lg:px-0 lg:py-8">
        <h1 className="max-sm:text-2xl">{event.name}</h1>
        <p className="flex items-center gap-2 max-sm:text-sm">
          <CalendarDays aria-hidden="true" className="size-4 shrink-0" />
          {dateTime(event.starts_at, event.timezone)}
        </p>
        <ul className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
          {map.promotions.map((p) => (
            <li key={p.name} className="flex gap-2">
              <Tag aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              <span>
                <strong>{p.name}:</strong> {p.rate_bps / 100}% off{p.sections.length > 0 && ` ${seatList(p.sections)}`}
                {p.min_seats > 1 && ` for ${p.min_seats} or more seats`}
                {p.ends_at && ` until ${dateTime(p.ends_at, event.timezone)}`}
              </span>
            </li>
          ))}
        </ul>
      </header>

      <div className="grid min-w-0 content-start gap-4">
        <div className="grid gap-3 px-4 empty:hidden lg:px-0">
          {connection && <Notice kind="info" text={connection} />}
          {myHold && (
            <Notice
              kind="info"
              text={`You have seats waiting for payment, ${minutesSeconds(Date.parse(myHold.expires_at) - now)} left.`}
              action="Go to checkout"
              onAction={() => navigate(`/checkout/${myHold.booking}`)}
            />
          )}
          {started && <Notice kind="info" text="This event has started. Seats are no longer for sale." />}
          {soldOut && !started && (
            <Notice kind="info" text="Every seat is taken right now. Reserved seats may come back within minutes." />
          )}
        </div>

        <div className="flex gap-2 overflow-x-auto px-4 py-1 lg:px-0" role="group" aria-label="Sections">
          {map.sections.map((s) => (
            <button
              key={s.id}
              className="grid min-w-26 flex-1 rounded-xl border bg-card px-3 py-2 text-left text-sm transition-colors hover:border-foreground aria-pressed:border-primary aria-pressed:bg-primary aria-pressed:text-primary-foreground"
              aria-pressed={s.id === section?.id}
              onClick={() => {
                setSectionId(s.id);
                document.getElementById(`section-${s.id}`)?.scrollIntoView({ block: "nearest" });
              }}
            >
              <strong className="text-base">{s.name}</strong>
              <span>{money(s.price_poisha)}</span>
              <span>{free.get(s.id)} free</span>
            </button>
          ))}
        </div>

        {section && (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 lg:px-0" role="group" aria-label={`Find seats together in ${section.name}`}>
            <span className="text-sm">Find seats together in {section.name}</span>
            <div className="flex flex-wrap gap-1.5">
              {Array.from({ length: event.max_seats }, (_, i) => i + 1).map((n) => (
                <Button
                  key={n}
                  variant="outline"
                  className="size-11 rounded-full border-input bg-card px-0 text-base hover:bg-accent"
                  onClick={() => findTogether(n)}
                  disabled={started}
                  aria-label={`${n} together in ${section.name}`}
                >
                  {n}
                </Button>
              ))}
            </div>
          </div>
        )}

        <div className="hall grid gap-3 pb-6 lg:gap-5 lg:rounded-xl">
          <div className="stage" aria-hidden="true">
            Stage
          </div>
          {map.sections.map((s) => (
            <section key={s.id} id={`section-${s.id}`} className={s.id === section?.id ? "min-w-0" : "min-w-0 max-lg:hidden"}>
              <h2 className="mb-1 px-4 text-white lg:text-center">
                {s.name} <span className="font-normal text-hall-text">{money(s.price_poisha)}</span>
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
      </div>

      <aside aria-label="Your selection" className="sticky bottom-0 z-10 lg:top-4 lg:bottom-auto lg:self-start">
        <Card className="max-h-[65vh] overflow-y-auto rounded-none border-t-4 border-t-marigold shadow-[0_-8px_24px_rgb(18_38_63/0.12)] max-lg:[--card-spacing:--spacing(3)] lg:max-h-[calc(100vh-2rem)] lg:rounded-xl lg:shadow-none">
          <CardContent className="grid gap-3 text-base">
            <h2 className="max-lg:sr-only">Your seats</h2>
            <div aria-live="polite" className="empty:hidden">
              {lost && (
                <Notice
                  kind="error"
                  text={lost + (selected.length && lost.includes("taken") ? " Your other seats are still selected." : "")}
                />
              )}
            </div>
            {selected.length === 0 ? (
              <p>Tap a free seat, or let us find seats together. Up to {event.max_seats} per booking.</p>
            ) : (
              <>
                <ul className="flex flex-wrap gap-1.5" aria-label="Selected seats">
                  {selected.map((label) => (
                    <li key={label}>
                      <Button
                        size="sm"
                        className="bg-marigold font-bold text-foreground hover:bg-marigold/80"
                        onClick={() => toggle(label)}
                        aria-label={`Remove seat ${label}`}
                      >
                        {label} <X aria-hidden="true" />
                      </Button>
                    </li>
                  ))}
                </ul>
                {violations.map((v) => (
                  <Notice key={v.rule} kind="error" text={v.message} />
                ))}
                {previewError && <Notice kind="error" text={previewError} />}
                <Collapsible defaultOpen={window.innerWidth >= 1024} className="grid grid-cols-[1fr_auto] items-center gap-x-3 lg:grid-cols-1 lg:gap-y-3">
                  <CollapsibleTrigger className="group flex justify-between gap-x-3 py-1 text-left max-lg:flex-col-reverse lg:items-center">
                    <span className="flex items-center gap-1 text-sm">
                      Details and coupon
                      <ChevronDown aria-hidden="true" className="size-4 shrink-0 transition-transform group-data-[state=open]:rotate-180" />
                    </span>
                    <strong className="text-lg whitespace-nowrap" data-testid="payable">
                      {preview?.price ? money(preview.price.payable_poisha) : "…"}
                    </strong>
                  </CollapsibleTrigger>
                  <CollapsibleContent className="grid gap-4 max-lg:order-last max-lg:col-span-2 max-lg:pt-3">
                    <div className="grid gap-2">
                      <Label htmlFor="coupon">Coupon code</Label>
                      <Input
                        id="coupon"
                        value={coupon}
                        maxLength={40}
                        autoComplete="off"
                        autoCapitalize="characters"
                        onChange={(e) => setCoupon(e.target.value.toUpperCase())}
                      />
                    </div>
                    {preview?.price && <PriceBreakdown price={preview.price} coupon={coupon.trim()} />}
                  </CollapsibleContent>
                  <Button size="lg" onClick={hold} disabled={holding || started || violations.length > 0}>
                    {holding ? "One moment…" : "Continue to checkout"}
                  </Button>
                </Collapsible>
                {error && <Notice kind="error" text={error} />}
              </>
            )}
          </CardContent>
        </Card>
      </aside>
    </div>
  );
}
