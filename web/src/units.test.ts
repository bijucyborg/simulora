import { expect, test } from "vitest";
import type { Entry, Kind } from "./types";
import { clock, dayName, figureText, fromInput, moment, percent, toInput } from "./units";

const START = "2027-01-04";
const entry = (kind: Kind, value: unknown, min: number | null = 0, max: number | null = null): Entry =>
  ({ label: "", path: "p", kind, value, min, max });

test.each([
  ["money", 2150, "21.5"], ["minutes", 660, "11"], ["length", 1200, "120"], ["weight", 14500, "14.5"],
  ["count", 5, "5"], ["percent", 25, "25"], ["moment", 1440 + 17 * 60, "2027-01-05T17:00"],
] as [Kind, number, string][])("%s survives the way to the input and back", (kind, value, text) => {
  expect(toInput(entry(kind, value), START)).toBe(text);
  expect(fromInput(entry(kind, value), text, START)).toEqual({ value });
});

test.each([
  ["count", "", "Enter a number."], ["count", "1.5", "Enter a whole number."], ["money", "-1", "Enter 0 or more."],
  ["moment", "", "Enter a date and time."], ["moment", "2026-12-31T10:00", "This is before the plan starts."],
] as [Kind, string, string][])("%s refuses '%s'", (kind, text, problem) => {
  expect(fromInput(entry(kind, 0), text, START)).toEqual({ problem });
});

test("limits are given in the unit shown", () => {
  expect(fromInput(entry("minutes", 0, 0, 600), "11", START)).toEqual({ problem: "Enter 10 or less." });
});

test("no float noise in cents", () => {
  expect(fromInput(entry("money", 0), "1.15", START)).toEqual({ value: 115 });
});

test.each([[0.505, "50%"], [0.515, "52%"], [0.585, "58%"], [0.506, "51%"], [1, "100%"], [0, "0%"]])(
  "%f is rounded as on the server", (share, text) => expect(percent(share)).toBe(text));

test("dates and figures read naturally", () => {
  expect(dayName(START, 1)).toBe("Tue 5");
  expect(moment(START, 1440 + 17 * 60)).toMatch(/Tue,? 5 Jan,? 17:00/);
  expect(clock(1320)).toBe("22:00");
  expect(figureText({ label: "", value: 445000, unit: "money", currency: "EUR" })).toBe("4,450.00 EUR");
  expect(figureText({ label: "", value: 0.62, unit: "percent", currency: "EUR" })).toBe("62%");
});
