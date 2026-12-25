import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { SeatMap, SeatState } from "./api";
import { currentState, LiveSeats, type LiveView, type Socket } from "./liveSeats";

class FakeSocket implements Socket {
  sent: string[] = [];
  onopen: Socket["onopen"] = null;
  onmessage: Socket["onmessage"] = null;
  onclose: Socket["onclose"] = null;
  send = (data: string) => void this.sent.push(data);
  close = vi.fn();
  opens = () => this.onopen?.call(this as never, new Event("open"));
  says = (message: unknown) =>
    this.onmessage?.call(this as never, new MessageEvent("message", { data: JSON.stringify(message) }));
  dies = () => this.onclose?.call(this as never, new CloseEvent("close"));
}

let server: { version: number; seats: Record<string, SeatState["state"]> };
let sockets: FakeSocket[];
let view: LiveView;
let load: ReturnType<typeof vi.fn<() => Promise<SeatMap>>>;
let live: LiveSeats;

const snapshot = () =>
  ({
    version: server.version,
    sections: [{ rows: [{ seats: Object.entries(server.seats).map(([label, state]) => ({ label, state })) }] }],
  }) as unknown as SeatMap;
const socket = () => sockets.at(-1)!;
const settle = () => vi.advanceTimersByTimeAsync(0);
const change = (label: string, state: "free" | "sold") => {
  server.seats[label] = state;
  server.version += 1;
  return { type: "seats", version: server.version, seats: [{ label, state }] };
};
const shown = (label: string) => view.seats.get(label)?.state;

beforeEach(async () => {
  vi.useFakeTimers();
  server = { version: 41, seats: { A: "free", B: "free", C: "free" } };
  sockets = [];
  load = vi.fn(async () => snapshot());
  live = new LiveSeats({
    load,
    open: () => (sockets.push(new FakeSocket()), socket()),
    onChange: (next) => (view = next),
    isFinal: (error) => error === "404",
  });
  live.start();
  socket().opens();
  await settle();
  load.mockClear();
});
afterEach(() => {
  live.stop();
  vi.useRealTimers();
});

test("is live after the socket opened and the map was loaded", () => {
  expect(view.status).toBe("live");
});

test("applies the next version without loading the map", () => {
  socket().says(change("A", "sold"));
  expect(shown("A")).toBe("sold");
  expect(load).not.toHaveBeenCalled();
});

test("D6: a gap in the versions loads the whole map", async () => {
  change("A", "sold"); // never delivered
  socket().says(change("B", "sold"));
  await settle();
  expect([shown("A"), shown("B")]).toEqual(["sold", "sold"]);
  expect(load).toHaveBeenCalledTimes(1);
});

test("D6: a lost last message is found by the next ping", async () => {
  change("A", "sold"); // never delivered, and nothing follows it
  await vi.advanceTimersByTimeAsync(5_000);
  expect(socket().sent).toEqual(["ping"]);
  socket().says({ type: "pong", version: 42 });
  await settle();
  expect(shown("A")).toBe("sold");
});

test("ignores old and repeated versions", () => {
  socket().says({ type: "seats", version: 41, seats: [{ label: "A", state: "sold" }] });
  expect(shown("A")).toBe("free");
});

test("a change that arrives while the map loads is not lost", async () => {
  const old = snapshot();
  let finish = () => {};
  load.mockImplementationOnce(() => new Promise((resolve) => (finish = () => resolve(old))));
  socket().says({ type: "pong", version: 99 }); // starts a load
  const message = change("C", "sold");
  socket().says(message);
  finish();
  await settle();
  expect(shown("C")).toBe("sold");
});

test("TC-21: catches up after 20 changes were missed offline", async () => {
  live.lineLost();
  expect(view.status).toBe("reconnecting");
  for (let i = 0; i < 20; i++) change("ABC"[i % 3]!, i % 2 ? "free" : "sold");
  live.lineBack();
  expect(sockets).toHaveLength(2);
  socket().opens();
  await settle();
  expect(view.status).toBe("live");
  expect(Object.fromEntries([...view.seats].map(([label, seat]) => [label, seat.state]))).toEqual(server.seats);
});

test("an unanswered ping means the line is dead, within 10 seconds", async () => {
  await vi.advanceTimersByTimeAsync(5_000);
  expect(socket().sent).toEqual(["ping"]);
  expect(view.status).toBe("live");
  await vi.advanceTimersByTimeAsync(5_000);
  expect(view.status).toBe("reconnecting");
  expect(sockets[0]!.close).toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(1_000);
  expect(sockets).toHaveLength(2);
});

test("a background tab with slow timers is not a dead line", async () => {
  socket().send = (data: string) => {
    socket().sent.push(data);
    socket().says({ type: "pong", version: 41 });
  };
  live.checkLine();
  vi.advanceTimersByTime(0);
  // The browser let no timer run for a minute, then runs one check.
  vi.setSystemTime(Date.now() + 60_000);
  vi.spyOn(performance, "now").mockReturnValue(performance.now() + 60_000);
  live.checkLine();
  expect(view.status).toBe("live");
  expect(sockets).toHaveLength(1);
  vi.restoreAllMocks();
});

test("a socket that never opens is given up and tried again", async () => {
  socket().dies();
  await vi.advanceTimersByTimeAsync(1_000);
  expect(sockets).toHaveLength(2);
  await vi.advanceTimersByTimeAsync(12_000);
  expect(sockets.length).toBeGreaterThan(2);
});

test("when the socket is refused, REST decides: the session is over", async () => {
  socket().dies();
  await vi.advanceTimersByTimeAsync(1_000);
  load.mockRejectedValueOnce("404");
  socket().dies(); // refused before it opened
  await settle();
  expect(view.status).toBe("failed");
});

test("a closed socket is opened again", async () => {
  socket().dies();
  expect(view.status).toBe("reconnecting");
  await vi.advanceTimersByTimeAsync(1_000);
  expect(sockets).toHaveLength(2);
});

test("a final error stops the retries", async () => {
  load.mockRejectedValueOnce("404");
  socket().says({ type: "pong", version: 99 });
  await settle();
  expect(view.status).toBe("failed");
  await vi.advanceTimersByTimeAsync(60_000);
  expect(sockets).toHaveLength(1);
});

test("a held seat becomes free at its end time without a message", () => {
  const seat: SeatState = { state: "held", until: "2026-12-31T18:08:00Z" };
  const end = Date.parse(seat.until);
  expect(currentState(seat, end - 1)).toBe("held");
  expect(currentState(seat, end)).toBe("free");
});
