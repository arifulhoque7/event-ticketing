const bdt = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2 });
const wholeBdt = new Intl.NumberFormat("en-US");

/** 722000 -> "7,220 BDT", 38115 -> "381.15 BDT" */
export function money(poisha: number): string {
  return `${(poisha % 100 === 0 ? wholeBdt : bdt).format(poisha / 100)} BDT`;
}

export function dateTime(iso: string, timeZone?: string): string {
  return new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone }).format(new Date(iso));
}

export function minutesSeconds(ms: number): string {
  const seconds = Math.max(0, Math.ceil(ms / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

export function seatList(labels: string[]): string {
  return labels.length < 2 ? labels.join("") : `${labels.slice(0, -1).join(", ")} and ${labels.at(-1)}`;
}
