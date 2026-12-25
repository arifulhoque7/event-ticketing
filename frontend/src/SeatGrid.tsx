import { Check, Ellipsis, X } from "lucide-react";
import { type KeyboardEvent, useState } from "react";
import type { Section } from "./api";
import { money } from "./format";

export type ShownState = "free" | "held" | "sold" | "selected";
const MARK = { free: null, held: <Ellipsis />, sold: <X />, selected: <Check /> };
const SAY: Record<ShownState, string> = {
  free: "free",
  held: "reserved by somebody else",
  sold: "sold",
  selected: "selected",
};

type Props = {
  section: Section;
  stateOf: (label: string) => ShownState;
  onToggle: (label: string) => void;
};

/** One Tab stop per section; the arrow keys, Home and End move between seats. */
export function SeatGrid({ section, stateOf, onToggle }: Props) {
  const [cursor, setCursor] = useState({ row: 0, seat: 0 });

  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    const row = section.rows[cursor.row];
    if (!row) return;
    const next = { ...cursor };
    if (event.key === "ArrowRight") next.seat += 1;
    else if (event.key === "ArrowLeft") next.seat -= 1;
    else if (event.key === "ArrowDown") next.row += 1;
    else if (event.key === "ArrowUp") next.row -= 1;
    else if (event.key === "Home") next.seat = 0;
    else if (event.key === "End") next.seat = row.seats.length - 1;
    else return;
    event.preventDefault();
    next.row = Math.max(0, Math.min(next.row, section.rows.length - 1));
    next.seat = Math.max(0, Math.min(next.seat, (section.rows[next.row]?.seats.length ?? 1) - 1));
    setCursor(next);
    event.currentTarget.querySelector<HTMLElement>(`[data-at="${next.row}-${next.seat}"]`)?.focus();
  };

  return (
    <div className="overflow-x-auto overscroll-x-contain py-1.5 pr-4 lg:grid lg:justify-center" role="group" aria-label={`${section.name} seats. Use the arrow keys to move.`} onKeyDown={move}>
      {section.rows.map((row, r) => (
        <div className="mb-1 flex w-max gap-1" key={row.label}>
          <span className="row-label" aria-hidden="true">
            {row.label}
          </span>
          {row.seats.map((seat, s) => {
            const state = stateOf(seat.label);
            const blocked = state === "held" || state === "sold";
            return (
              <button
                key={seat.label}
                type="button"
                className="seat"
                data-state={state}
                data-at={`${r}-${s}`}
                data-seat={seat.label}
                tabIndex={cursor.row === r && cursor.seat === s ? 0 : -1}
                aria-pressed={state === "selected"}
                aria-disabled={blocked}
                aria-label={`Seat ${seat.label}, ${money(section.price_poisha)}, ${SAY[state]}`}
                onFocus={() => setCursor({ row: r, seat: s })}
                onClick={() => !blocked && onToggle(seat.label)}
              >
                <span className="seat-number">{seat.number}</span>
                {MARK[state]}
              </button>
            );
          })}
        </div>
      ))}
    </div>
  );
}

export function Legend() {
  return (
    <ul className="flex flex-wrap justify-center gap-x-5 gap-y-2 px-4 text-sm" aria-label="Meaning of the seat marks">
      {(["free", "selected", "held", "sold"] as const).map((state) => (
        <li key={state} className="flex items-center gap-2">
          <span className="seat size-6!" data-state={state} aria-hidden="true">
            {MARK[state]}
          </span>
          {{ free: "Free", selected: "Yours", held: "Reserved", sold: "Sold" }[state]}
        </li>
      ))}
    </ul>
  );
}
