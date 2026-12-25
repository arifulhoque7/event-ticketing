export type SeatState = { state: "free" | "sold" } | { state: "held"; until: string };
export type SeatInfo = SeatState & { label: string; number: number };
export type EventInfo = {
  id: number;
  name: string;
  starts_at: string;
  timezone: string;
  max_seats: number;
  hold_minutes: number;
};
export type Section = {
  id: number;
  name: string;
  price_poisha: number;
  rows: { label: string; seats: SeatInfo[] }[];
};
export type SeatMap = {
  server_time: string;
  version: number;
  event: EventInfo;
  promotions: { name: string; rate_bps: number; min_seats: number; sections: string[]; ends_at: string | null }[];
  my_hold: { booking: number; expires_at: string } | null;
  sections: Section[];
};
export type Price = {
  gross_poisha: number;
  early_bird_poisha: number;
  subtotal_poisha: number;
  discount_poisha: number;
  discount_name: string;
  coupon_not_used: boolean;
  service_fee_poisha: number;
  vat_poisha: number;
  payable_poisha: number;
};
export type Violation = { rule: string; seats: string[]; message: string };
export type Preview = { violations: Violation[]; price: Price | null };
export type PaymentStatus = "pending" | "failed" | "amount_mismatch" | "succeeded" | "refund_due";
export type Booking = {
  id: number;
  event: Pick<EventInfo, "id" | "name" | "starts_at" | "timezone">;
  status: "held" | "expired" | "paid" | "cancelled";
  held_at: string;
  expires_at: string;
  paid_at: string | null;
  coupon: string;
  price: Price;
  seats: {
    label: string;
    price_poisha: number;
    early_bird_poisha: number;
    net_poisha: number;
    ticket: string | null;
    refund_poisha: number | null;
  }[];
  refunded_poisha: number;
  payments: { ref: string; status: PaymentStatus; amount_bdt: number }[];
};
export type BookingDetail = Booking & { server_time: string; refund_rate_bps: number };
export type User = { id: number; email: string; role: "customer" | "organizer" };
export type Summary = {
  days: { date: string; revenue_poisha: number; bookings: number }[];
  sections: { name: string; seats: number; sold: number; occupancy_percent: string }[];
  refunds_poisha: number;
};
export type BookingRow = {
  id: number;
  email: string;
  status: Booking["status"];
  held_at: string;
  seats: string[];
  payable_poisha: number;
};
export type PaymentProblem = {
  ref: string;
  booking: number;
  customer: string;
  status: PaymentStatus;
  amount_bdt: number;
  problem: string;
};

/** The server answered, but with an error. A network failure throws a TypeError instead. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly violations: Violation[] = [],
    readonly taken: string[] = [],
  ) {
    super(message);
  }
}

function csrfToken(): string {
  return /(?:^|; )csrftoken=([^;]+)/.exec(document.cookie)?.[1] ?? "";
}

async function call<T>(method: "GET" | "POST", path: string, body?: unknown, headers?: Record<string, string>) {
  const response = await fetch(`/api${path}`, {
    method,
    headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken(), ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(15_000),
  });
  const data = await response.json().catch(() => null);
  if (response.status === 401) location.reload(); // the session is over: the page starts again at the sign-in
  if (!response.ok) {
    const message =
      response.status === 429
        ? "Too many attempts in one minute. Wait a moment, then try again."
        : (data?.detail ?? "The server could not answer. Try again.");
    throw new ApiError(response.status, message, data?.violations, data?.taken);
  }
  return data as T;
}

export const get = <T>(path: string) => call<T>("GET", path);
export const post = <T>(path: string, body: unknown = {}, headers?: Record<string, string>) =>
  call<T>("POST", path, body, headers);

export function errorText(error: unknown): string {
  return error instanceof ApiError ? error.message : "No connection to the server. Check your network and try again.";
}
