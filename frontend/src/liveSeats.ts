import type { SeatMap, SeatState } from "./api";

export type LiveStatus = "loading" | "live" | "reconnecting" | "failed";
export type LiveView = { status: LiveStatus; map: SeatMap | null; seats: ReadonlyMap<string, SeatState> };

type SeatsMessage = { type: "seats"; version: number; seats: ({ label: string } & SeatState)[] };
type Message = SeatsMessage | { type: "pong"; version: number };

export type Socket = Pick<WebSocket, "send" | "close" | "onopen" | "onmessage" | "onclose">;
type Options = {
  load: () => Promise<SeatMap>;
  open: () => Socket;
  onChange: (view: LiveView) => void;
  /** True when trying again is pointless, for example a 404. */
  isFinal: (error: unknown) => boolean;
};

const PING_EVERY_MS = 5_000;
const ANSWER_WITHIN_MS = 4_500; // a little under PING_EVERY_MS, so the next check can already decide
const RETRY_MS = [500, 1_000, 2_000, 4_000];

/**
 * Keeps one seat map equal to the server's.
 *
 * Connect first, then load the map; messages that arrive while it loads wait in a queue. Every change has
 * the next version number. When a number is missing, or after any reconnect, the whole map is loaded again.
 */
export class LiveSeats {
  private map: SeatMap | null = null;
  private seats = new Map<string, SeatState>();
  private version = 0;
  private status: LiveStatus = "loading";
  private socket: Socket | null = null;
  private connected = false;
  private loading = false;
  private loadAgain = false;
  private queue: SeatsMessage[] = [];
  private lastHeard = 0;
  private waitingSince = 0; // when we last sent a ping, or started to connect
  private attempt = 0;
  private stopped = false;
  private pinger?: ReturnType<typeof setInterval>;
  private retry?: ReturnType<typeof setTimeout>;

  constructor(private readonly options: Options) {}

  start(): void {
    this.connect();
    void this.reload(); // does not wait for the socket, so the map also shows where sockets are blocked
    this.pinger = setInterval(() => this.checkLine(), PING_EVERY_MS);
  }

  stop(): void {
    this.stopped = true;
    clearInterval(this.pinger);
    clearTimeout(this.retry);
    this.dropSocket();
  }

  /** The browser says the network is gone. */
  lineLost(): void {
    if (this.stopped || this.status === "failed") return;
    this.dropSocket();
    this.setStatus(this.map ? "reconnecting" : "loading");
    clearTimeout(this.retry);
    const wait = RETRY_MS[Math.min(this.attempt++, RETRY_MS.length - 1)] ?? 0;
    this.retry = setTimeout(() => this.connect(), wait + Math.random() * 500);
  }

  /** The browser says the network is back: do not wait for the next retry. */
  lineBack(): void {
    if (this.stopped || this.connected || this.status === "failed") return;
    clearTimeout(this.retry);
    this.connect();
  }

  private connect(): void {
    if (this.stopped) return;
    this.dropSocket();
    const socket = this.options.open();
    this.socket = socket;
    this.waitingSince = performance.now();
    socket.onopen = () => {
      this.connected = true;
      this.attempt = 0;
      this.lastHeard = performance.now();
      void this.reload();
    };
    socket.onmessage = (event) => {
      this.lastHeard = performance.now();
      this.receive(JSON.parse(String(event.data)) as Message);
    };
    socket.onclose = () => {
      // Refused before it opened: the session may be over, or sockets are blocked here. REST tells which.
      if (!this.connected) void this.reload();
      this.lineLost();
    };
  }

  private dropSocket(): void {
    const socket = this.socket;
    this.socket = null;
    this.connected = false;
    if (!socket) return;
    socket.onopen = socket.onmessage = socket.onclose = null; // a dead line may report its end minutes later
    socket.close();
  }

  /**
   * The line is dead when a ping stays unanswered. Silence alone proves nothing: browsers slow the timers of
   * background tabs down to one a minute, so a long time without a message is normal there.
   */
  checkLine(): void {
    if (!this.socket) return;
    const now = performance.now();
    const answered = this.connected && this.lastHeard >= this.waitingSince;
    if (answered) {
      this.waitingSince = now;
      this.socket.send("ping");
    } else if (now - this.waitingSince >= ANSWER_WITHIN_MS) {
      this.lineLost();
    }
  }

  private receive(message: Message): void {
    if (message.type === "seats" && this.loading) {
      this.queue.push(message);
      return;
    }
    if (message.version <= this.version) return;
    if (message.type === "seats" && message.version === this.version + 1) {
      this.apply(message);
      this.publish();
    } else {
      void this.reload(); // we missed at least one change
    }
  }

  private apply(message: SeatsMessage): void {
    for (const { label, ...state } of message.seats) this.seats.set(label, state);
    this.version = message.version;
  }

  private async reload(): Promise<void> {
    if (this.loading) {
      this.loadAgain = true;
      return;
    }
    this.loading = true;
    this.loadAgain = false;
    const startedOnline = this.connected;
    try {
      const map = await this.options.load();
      if (this.stopped) return;
      this.map = map;
      this.version = map.version;
      this.seats = new Map(map.sections.flatMap((s) => s.rows.flatMap((r) => r.seats.map((seat) => [seat.label, seat]))));
      for (const message of this.queue.toSorted((a, b) => a.version - b.version)) {
        if (message.version === this.version + 1) this.apply(message);
        else if (message.version > this.version) this.loadAgain = true;
      }
      if (this.connected && startedOnline && !this.loadAgain) this.status = "live";
      this.publish();
    } catch (error) {
      if (this.stopped) return;
      if (this.options.isFinal(error)) {
        this.dropSocket();
        this.setStatus("failed");
      } else if (this.connected) {
        this.lineLost();
      }
    } finally {
      this.queue = [];
      this.loading = false;
      if (this.loadAgain && !this.stopped) void this.reload();
    }
  }

  private setStatus(status: LiveStatus): void {
    this.status = status;
    this.publish();
  }

  private publish(): void {
    if (!this.stopped) this.options.onChange({ status: this.status, map: this.map, seats: new Map(this.seats) });
  }
}

/** A held seat is free from the second its hold ends. No message is needed for that. */
export function currentState(seat: SeatState | undefined, now: number): SeatState["state"] {
  if (!seat) return "sold";
  return seat.state === "held" && Date.parse(seat.until) <= now ? "free" : seat.state;
}
