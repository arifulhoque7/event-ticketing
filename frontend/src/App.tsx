import { useEffect, useState } from "react";
import { Link, Navigate, NavLink, Route, Routes, useNavigate, useParams } from "react-router";
import { errorText, type EventInfo, get, post, type User } from "./api";
import { dateTime } from "./format";
import { useLoad } from "./hooks";
import { CalendarDays, ChevronRight, Ticket } from "lucide-react";
import { Button } from "./components/ui/button";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "./components/ui/empty";
import { BookingPage, BookingsPage } from "./pages/BookingPage";
import { CheckoutPage } from "./pages/CheckoutPage";
import { DashboardPage } from "./pages/DashboardPage";
import { LoginPage } from "./pages/LoginPage";
import { SeatMapPage } from "./pages/SeatMapPage";
import { Loading, LoadError, Page } from "./ui";

export function App() {
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const [error, setError] = useState("");
  const navigate = useNavigate();

  const loadUser = () => {
    setError("");
    get<{ user: User | null }>("/auth/me").then(
      (answer) => setUser(answer.user),
      (problem: unknown) => setError(errorText(problem)),
    );
  };
  useEffect(loadUser, []);

  if (error) return <LoadError error={error} retry={loadUser} />;
  if (user === undefined) return <Loading what="your account" />;
  if (user === null) return <LoginPage onSignedIn={setUser} />;

  const signOut = async () => {
    await post("/auth/logout").catch(() => undefined);
    setUser(null);
    navigate("/");
  };

  return (
    <>
      <a className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:m-2 focus:bg-card focus:p-2" href="#main">
        Skip to content
      </a>
      <header className="border-b bg-card">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-2 px-4">
          <Link to="/" className="flex items-center gap-2 font-bold" aria-label="Concert seats, all events">
            <Ticket aria-hidden="true" className="size-7 -rotate-12 rounded-md bg-marigold p-1" />
            <span className="max-sm:hidden">Concert seats</span>
          </Link>
          <nav aria-label="Main" className="flex items-center">
            <Tab to="/">Events</Tab>
            {user.role === "customer" && <Tab to="/bookings">My bookings</Tab>}
            <Button variant="ghost" size="sm" onClick={signOut} title={user.email}>
              Sign out
            </Button>
          </nav>
        </div>
      </header>
      <main id="main" tabIndex={-1}>
        <Routes>
          <Route path="/" element={<EventsPage user={user} />} />
          {user.role === "customer" ? (
            <>
              <Route path="/events/:id" element={<ById page={SeatMapPage} />} />
              <Route path="/checkout/:id" element={<ById page={CheckoutPage} />} />
              <Route path="/bookings" element={<BookingsPage />} />
              <Route path="/bookings/:id" element={<ById page={BookingPage} />} />
            </>
          ) : (
            <Route path="/events/:id" element={<ById page={DashboardPage} />} />
          )}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </>
  );
}

function Tab({ to, children }: { to: string; children: string }) {
  return (
    <Button variant="ghost" size="sm" asChild className="aria-[current=page]:underline aria-[current=page]:decoration-marigold aria-[current=page]:decoration-3 aria-[current=page]:underline-offset-8">
      <NavLink to={to} end>
        {children}
      </NavLink>
    </Button>
  );
}

function ById({ page: Page }: { page: (props: { id: number }) => React.ReactNode }) {
  const id = Number(useParams().id);
  // The key gives every id a fresh page, so no state leaks from one event or booking to the next.
  return Number.isInteger(id) && id > 0 ? <Page key={id} id={id} /> : <Navigate to="/" replace />;
}

function EventsPage({ user }: { user: User }) {
  const { data, error, reload } = useLoad<{ events: EventInfo[] }>("/events");
  if (error) return <LoadError error={error} retry={reload} />;
  if (!data) return <Loading what="events" />;
  return (
    <Page>
      <h1>{user.role === "organizer" ? "Your events" : "Upcoming events"}</h1>
      {data.events.length === 0 && (
        <Empty className="border">
          <EmptyHeader>
            <EmptyTitle>No events yet</EmptyTitle>
            <EmptyDescription>New events appear here as soon as they are loaded.</EmptyDescription>
          </EmptyHeader>
        </Empty>
      )}
      <ul className="grid gap-3">
        {data.events.map((event) => (
          <li key={event.id}>
            <Link
              to={`/events/${event.id}`}
              className="group flex items-center gap-4 rounded-xl border bg-card p-4 transition-colors hover:border-foreground sm:p-5"
            >
              <CalendarDays aria-hidden="true" className="size-6 shrink-0 text-muted-foreground" />
              <span className="grid flex-1 gap-0.5">
                <strong className="text-lg leading-tight">{event.name}</strong>
                <span className="text-muted-foreground">{dateTime(event.starts_at, event.timezone)}</span>
              </span>
              <span className="font-semibold max-sm:sr-only">{user.role === "organizer" ? "Open dashboard" : "Choose seats"}</span>
              <ChevronRight aria-hidden="true" className="size-5 shrink-0" />
            </Link>
          </li>
        ))}
      </ul>
    </Page>
  );
}
