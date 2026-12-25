import { useCallback, useEffect, useState } from "react";
import { ApiError, errorText, get, type SeatMap } from "./api";
import { LiveSeats, type LiveView } from "./liveSeats";
import { serverNow, syncServerClock } from "./serverClock";

/** The server's time, refreshed every second. */
export function useServerNow(): number {
  const [now, setNow] = useState(serverNow);
  useEffect(() => {
    const timer = setInterval(() => setNow(serverNow()), 1_000);
    return () => clearInterval(timer);
  }, []);
  return now;
}

/** What to say about the connection. A blip that heals within two seconds is not worth a message. */
export function useConnectionMessage(status: LiveView["status"]): string {
  const [message, setMessage] = useState("");
  useEffect(() => {
    if (status !== "reconnecting") {
      setMessage("");
      return;
    }
    const show = () =>
      setMessage(
        navigator.onLine
          ? "Live updates are interrupted, so this map may be out of date. We are reconnecting."
          : "You are offline, so this map may be out of date. It updates as soon as you are back online.",
      );
    if (!navigator.onLine) show();
    const timer = setTimeout(show, 2_000);
    window.addEventListener("online", show);
    window.addEventListener("offline", show);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("online", show);
      window.removeEventListener("offline", show);
    };
  }, [status]);
  return message;
}

export function useLiveSeats(eventId: number): LiveView {
  const [view, setView] = useState<LiveView>({ status: "loading", map: null, seats: new Map() });
  useEffect(() => {
    const live = new LiveSeats({
      load: async () => {
        const map = await get<SeatMap>(`/events/${eventId}/seat-map`);
        syncServerClock(map.server_time);
        return map;
      },
      open: () => new WebSocket(`${location.origin.replace(/^http/, "ws")}/ws/events/${eventId}`),
      onChange: setView,
      isFinal: (error) => error instanceof ApiError && error.status < 500,
    });
    const lost = () => live.lineLost();
    const back = () => live.lineBack();
    live.start();
    window.addEventListener("offline", lost);
    window.addEventListener("online", back);
    const seen = () => document.visibilityState === "visible" && live.checkLine();
    document.addEventListener("visibilitychange", seen);
    return () => {
      live.stop();
      window.removeEventListener("offline", lost);
      window.removeEventListener("online", back);
      document.removeEventListener("visibilitychange", seen);
    };
  }, [eventId]);
  return view;
}

/** Loads a path, keeps the last good answer, and can ask again on a timer. */
export function useLoad<T>(path: string | null, everyMs = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [turn, setTurn] = useState(0);
  const reload = useCallback(() => setTurn((n) => n + 1), []);

  useEffect(() => {
    if (!path) return;
    let current = true;
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const answer = await get<T>(path);
        if (!current) return;
        setData(answer);
        setError("");
      } catch (problem) {
        if (!current) return;
        setError(errorText(problem));
      }
      if (everyMs) timer = setTimeout(load, everyMs);
    };
    void load();
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [path, everyMs, turn]);

  return { data, error, reload };
}
