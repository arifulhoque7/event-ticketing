// Time rules follow the server. The browser only measures how long ago the server told us the time,
// with performance.now(), which does not move when somebody changes the computer's clock.
let serverMs = Date.now();
let measuredAt = performance.now();

export function syncServerClock(serverTime: string): void {
  serverMs = Date.parse(serverTime);
  measuredAt = performance.now();
}

export function serverNow(): number {
  return serverMs + (performance.now() - measuredAt);
}
