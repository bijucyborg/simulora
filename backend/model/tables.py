"""Business tables, their columns, and cleaning rows into them."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from pydantic import BaseModel


@dataclass(frozen=True)
class Col:
    kind: str  # text, number, whole, date, moment, clock
    about: str
    required: bool = True


KEYS = {"people": ["id"], "steps": ["id"], "shifts": ["id"], "products": ["id"], "parts": ["id"], "abilities": ["person", "step"],
        "work": ["product", "step"], "contents": ["product", "item"]}

TABLES: dict[str, tuple[str, dict[str, Col]]] = {
    "people": ("Who can work", {
        "id": Col("text", "Unique"), "name": Col("text", "", False),
        "cost_per_hour": Col("number", "In whole currency, not cents", False), "hours_per_week": Col("number", "Most hours", False)}),
    "abilities": ("Which person can do which step. Person * means everybody, step * means every step", {
        "person": Col("text", "id in people"), "step": Col("text", "id in steps")}),
    "absences": ("When people are away", {
        "person": Col("text", "id in people"), "first_day": Col("date", ""), "last_day": Col("date", "Included")}),
    "shifts": ("Working times people can be planned on, repeated every day", {
        "id": Col("text", "Unique"), "name": Col("text", "", False), "start": Col("clock", "Such as 06:00"),
        "end": Col("clock", ""), "break_minutes": Col("number", "", False)}),
    "steps": ("Work places, machines or desks where work is done", {
        "id": Col("text", "Unique"), "name": Col("text", "", False),
        "places": Col("whole", "How many can work there at the same time")}),
    "products": ("What is made, handled or served: goods, jobs, kinds of customers", {
        "id": Col("text", "Unique"), "name": Col("text", "", False), "in_stock": Col("number", "Finished and available", False)}),
    "work": ("Which steps one unit of a product goes through", {
        "product": Col("text", "id in products"), "step": Col("text", "id in steps"),
        "position": Col("number", "Order of the steps", False), "minutes": Col("number", "Minutes of one person for ONE unit")}),
    "contents": ("What one unit of a product uses up: parts, or other products", {
        "product": Col("text", "id in products"), "item": Col("text", "id in parts or products"),
        "quantity": Col("number", "For ONE unit")}),
    "parts": ("Purchased things that are used up", {
        "id": Col("text", "Unique"), "name": Col("text", "", False), "in_stock": Col("number", "Available now")}),
    "deliveries": ("Expected deliveries of parts from suppliers", {
        "item": Col("text", "id in parts"), "arrives": Col("moment", ""), "quantity": Col("number", "")}),
    "demand": ("What has to be finished, and by when", {
        "id": Col("text", "Order or job number"), "product": Col("text", "id in products"), "quantity": Col("number", ""),
        "due": Col("moment", "When it must be finished")}),
    "arrivals": ("Customers, calls or jobs that turn up by themselves", {
        "product": Col("text", "id in products"), "start": Col("clock", ""), "end": Col("clock", ""),
        "per_hour": Col("number", "Average number per hour in this period")}),
}


class Cleaned(BaseModel):
    rows: list[dict]
    left_out: list[str] = []
    problems: list[str] = []


def _clean(value: object, kind: str) -> object:
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip()
    if kind == "text":
        return re.sub(r"^(-?\d+)\.0$", r"\1", text)
    if kind in ("number", "whole"):
        n = float(text)
        if not 0 <= n < 1e12 or (kind == "whole" and n != int(n)):
            raise ValueError
        return int(n) if n == int(n) else n
    if kind == "clock":
        if m := re.fullmatch(r"(?:.*T)?(\d{1,2}):(\d{2})(?::\d{2}.*)?", text):
            hours, minutes = int(m[1]), int(m[2])
        else:
            n = float(text)  # some systems write 8.5 for half past eight
            hours, minutes = int(n), round(n % 1 * 60)
        if not (0 <= hours < 24 and 0 <= minutes < 60) and (hours, minutes) != (24, 0):
            raise ValueError
        return f"{hours:02}:{minutes:02}"
    if kind == "date":
        return date.fromisoformat(text[:10]).isoformat()
    datetime.fromisoformat(text)
    return text


def clean(table: str, rows: list[dict]) -> Cleaned:
    """Checked rows, and in plain words what was dropped. Nothing disappears silently."""
    _, columns = TABLES[table]
    out, missing, wrong, seen, double = [], defaultdict(int), defaultdict(list), {}, 0
    if rows and (unknown := set(rows[0]) - set(columns)):
        return Cleaned(rows=[], problems=[f"{table} has no column {', '.join(sorted(unknown))}. It has: {', '.join(columns)}."])
    if rows and (absent := [k for k, c in columns.items() if c.required and k not in rows[0]]):
        return Cleaned(rows=[], problems=[f"{table} also needs: {', '.join(absent)}."])
    for row in rows:
        new, good = {}, True
        for k, c in columns.items():
            try:
                new[k] = _clean(row.get(k), c.kind)
            except (ValueError, OverflowError):
                new[k] = None
                wrong[k].append(str(row.get(k))[:30])
                good = good and not c.required
                continue
            if new[k] is None and c.required:
                missing[k] += 1
                good = False
        if not good:
            continue
        if key := tuple(new[k] for k in KEYS.get(table, [])):
            if key in seen:
                double += seen[key] != new
                continue
            seen[key] = new
        out.append(new)
    notes = [f"{n} of {len(rows)} rows for {table} left out: {k} is empty." for k, n in missing.items()]
    notes += [f"{len(v)} of {len(rows)} rows for {table} had an unusable {k}, for example {v[0]!r}." for k, v in wrong.items()]
    if double:
        notes.append(f"{double} rows for {table} contradict an earlier row with the same {' and '.join(KEYS[table])} and were left out.")
    return Cleaned(rows=out, left_out=notes, problems=[] if out or not rows else [f"No usable rows for {table}."])
