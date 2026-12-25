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
    return () => {
      live.stop();
      window.removeEventListener("offline", lost);
      window.removeEventListener("online", back);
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
