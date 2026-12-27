/** Everything the planner stores in cents, minutes, millimetres and grams, turned into what people use, and back. */
import type { Entry, Figure, Kind } from "./types";

const LOCALE = "en-GB";
const SCALE: Partial<Record<Kind, number>> = { money: 100, minutes: 60, length: 10, weight: 1000 };
export const UNIT: Partial<Record<Kind, string>> = { percent: "%", minutes: "hours", length: "cm", weight: "kg" };

const midnight = (startDate: string) => Date.parse(`${startDate}T00:00:00Z`);
const format = (ms: number, options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat(LOCALE, { timeZone: "UTC", ...options }).format(ms);

export const dayName = (startDate: string, day: number, long = false) =>
  format(midnight(startDate) + day * 86_400_000,
    long ? { weekday: "long", day: "numeric", month: "long" } : { weekday: "short", day: "numeric" });

export const moment = (startDate: string, minute: number) =>
  format(midnight(startDate) + minute * 60_000,
    { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

/** When something was made, in the reader's own time zone. */
export const madeAt = (iso: string) => new Intl.DateTimeFormat(LOCALE,
  { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(Date.parse(iso));

export const clock = (minute: number) =>
  `${String(Math.floor(minute / 60) % 24).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}`;

/** Rounds a half to the even number, as the server does, so that chat and screen never differ. */
export function percent(share: number): string {
  const exact = share * 100;
  const low = Math.floor(exact);
  return `${exact - low === 0.5 ? low + (low % 2) : Math.round(exact)}%`;
}

export function figureText(f: Figure): string {
  if (typeof f.value === "string") return f.value;
  if (f.unit === "money")
    return `${new Intl.NumberFormat(LOCALE, { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(f.value / 100)} ${f.currency}`;
  if (f.unit === "percent") return percent(f.value);
  const digits = f.unit === "hours" ? 1 : 0;
  const text = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: digits }).format(f.value);
  return f.unit === "hours" ? `${text} hours` : text;
}

/** The text an input shows for a stored value. */
export function toInput(entry: Pick<Entry, "kind" | "value">, startDate: string): string {
  if (entry.kind === "moment")
    return new Date(midnight(startDate) + Number(entry.value) * 60_000).toISOString().slice(0, 16);
  return String(Number(entry.value) / (SCALE[entry.kind] ?? 1));
}

/** The stored value for what was typed, or a message saying what is wrong. */
export function fromInput(entry: Entry, text: string, startDate: string): { value: number } | { problem: string } {
  const scale = SCALE[entry.kind] ?? 1;
  const value = text.trim() === "" ? NaN : entry.kind === "moment"
    ? Math.round((Date.parse(`${text.slice(0, 16)}:00Z`) - midnight(startDate)) / 60_000)
    : Math.round(Number(text) * scale);
  if (!Number.isFinite(value)) return { problem: entry.kind === "moment" ? "Enter a date and time." : "Enter a number." };
  if (scale === 1 && entry.kind !== "moment" && !Number.isInteger(Number(text))) return { problem: "Enter a whole number." };
  if (entry.min !== null && value < entry.min)
    return { problem: entry.kind === "moment" ? "This is before the plan starts." : `Enter ${entry.min / scale} or more.` };
  if (entry.max !== null && value > entry.max) return { problem: `Enter ${entry.max / scale} or less.` };
  return { value };
}
