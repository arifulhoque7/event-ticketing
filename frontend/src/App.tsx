import { useEffect, useState } from "react";
import { Link, Navigate, NavLink, Route, Routes, useNavigate, useParams } from "react-router";
import { errorText, type EventInfo, get, post, type User } from "./api";
import { dateTime } from "./format";
import { useLoad } from "./hooks";
import { BookingPage, BookingsPage } from "./pages/BookingPage";
import { CheckoutPage } from "./pages/CheckoutPage";
import { DashboardPage } from "./pages/DashboardPage";
import { LoginPage } from "./pages/LoginPage";
import { SeatMapPage } from "./pages/SeatMapPage";
import { Notice } from "./ui";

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

  if (error) return <Notice kind="error" text={error} action="Try again" onAction={loadUser} />;
  if (user === undefined) return <p className="page">Loading…</p>;
  if (user === null) return <LoginPage onSignedIn={setUser} />;

  const signOut = async () => {
    await post("/auth/logout").catch(() => undefined);
    setUser(null);
    navigate("/");
  };

  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="top">
        <Link to="/" className="brand">
          Concert seats
        </Link>
        <nav aria-label="Main">
          <NavLink to="/" end>
            Events
          </NavLink>
          {user.role === "customer" && <NavLink to="/bookings">My bookings</NavLink>}
          <button className="link" onClick={signOut} title={user.email}>
            Sign out
          </button>
        </nav>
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

function ById({ page: Page }: { page: (props: { id: number }) => React.ReactNode }) {
  const id = Number(useParams().id);
  // The key gives every id a fresh page, so no state leaks from one event or booking to the next.
  return Number.isInteger(id) && id > 0 ? <Page key={id} id={id} /> : <Navigate to="/" replace />;
}

function EventsPage({ user }: { user: User }) {
  const { data, error, reload } = useLoad<{ events: EventInfo[] }>("/events");
  if (error) return <Notice kind="error" text={error} action="Try again" onAction={reload} />;
  if (!data) return <p className="page">Loading events…</p>;
  return (
    <div className="page">
      <h1>{user.role === "organizer" ? "Your events" : "Upcoming events"}</h1>
      {data.events.length === 0 && <p>No events yet. New events appear here as soon as they are loaded.</p>}
      <ul className="events">
        {data.events.map((event) => (
          <li key={event.id}>
            <Link to={`/events/${event.id}`}>
              <strong>{event.name}</strong>
              <span>{dateTime(event.starts_at, event.timezone)}</span>
              <span className="go">{user.role === "organizer" ? "Open dashboard" : "Choose seats"}</span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
