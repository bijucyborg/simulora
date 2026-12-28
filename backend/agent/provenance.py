"""Which values of a scenario came from the user, and which the assistant filled in by itself.

Decided by comparing values with the user's own words, never by asking the model. Like `grounding.py` a guard, not a proof: a
value counts as given when it occurs in what the user wrote, even if it was meant for something else.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from datetime import date, timedelta

from packs.fields import Entry, Section

from .grounding import NUMBER, known_numbers, readings
from .paths import Change

SCALES = {"money": (1, 100), "minutes": (1, 60), "length": (1, 10, 1000), "weight": (1, 1000)}
PLACEHOLDER = re.compile(r"(.{1,30}?)\s*\d{1,3}")


class Said:
    """Everything the user wrote."""

    def __init__(self, texts: list[str]):
        self.text, self.numbers = "\n".join(texts).casefold(), known_numbers(texts)

    def number(self, value: float, scales=(1,)) -> bool:
        return any(abs(value / s - k) < 1e-6 for s in scales for k in self.numbers)

    def words(self, text: str) -> bool:
        return re.search(rf"(?<!\w){re.escape(text.casefold().strip())}(?!\w)", self.text) is not None

    def day(self, moment: date) -> bool:
        return self.words(f"{moment:%A}") or self.words(str(moment))


def entries(sections: list[Section]) -> Iterator[tuple[str, str, Entry]]:
    """A lasting key for each value, and what people call it."""
    for section in sections:
        for row in section.rows:
            for e in row.entries:
                label = row.label if e.path.startswith("rules.") else e.label
                yield e.path or f"{section.title}/{row.label}/{e.label}", f"{section.title}: {label}" if label else section.title, e


def _given(e: Entry, said: Said, start: date) -> bool:
    if e.kind == "text":
        found = [r for m in NUMBER.findall(e.value) for r in readings(m) if r] + [
            float(x) for m in re.findall(r"(\d+):(\d+)", e.value) for x in m if int(x)]
        return all(said.number(n) for n in found) if found else all(said.words(x) for x in e.value.split(", "))
    if e.kind == "toggle":
        return True
    if e.kind == "day":
        return said.day(start + timedelta(e.value))
    if e.kind == "days":
        return all(said.day(start + timedelta(d)) for d in e.value)
    if e.kind == "moment":
        hour, minute = divmod(e.value % 1440, 60)
        return said.day(start + timedelta(e.value // 1440)) and said.number(hour) and (not minute or said.number(minute))
    return said.number(e.value, SCALES.get(e.kind, (1,)))


def _is_default(scenario, e: Entry) -> bool:
    """The planner's own standard value, not the model's idea."""
    head, _, rest = e.path.partition(".")
    field = type(scenario).model_fields.get(head)
    if field is None or not rest or field.is_required():
        return False
    return getattr(field.get_default(call_default_factory=True), rest, None) == e.value


def assumed(assumptions: Callable, scenario, texts: list[str]) -> list[str]:
    said = Said(texts)
    return [key for key, _, e in entries(assumptions(scenario))
            if not _is_default(scenario, e) and not _given(e, said, scenario.start_date)]


def _change_given(change: Change, said: Said) -> bool:
    try:
        value = json.loads(change.value or "null")
    except ValueError:
        return True
    if isinstance(value, dict) or (isinstance(value, list) and any(isinstance(v, dict) for v in value)):
        return False  # whole records: look at each value
    if isinstance(value, bool) or not isinstance(value, int | float):
        return True
    if change.op == "multiply":
        return said.number(value) or said.number(abs(round((value - 1) * 100, 6)))
    return said.number(abs(value), (1, 10, 60, 100, 1000, 1440))


def after_change(assumptions: Callable, old, new, before: list[str], changes: list[Change], texts: list[str] | None) -> list[str]:
    """Texts are given when the assistant made the change. A value that a person changed on screen is theirs."""
    was = {key: e.value for key, _, e in entries(assumptions(old))}
    said = Said(texts) if texts is not None else None
    asked = said is None or all(_change_given(c, said) for c in changes)
    out = []
    for key, _, e in entries(assumptions(new)):
        if key in was and was[key] == e.value:
            if key in before:
                out.append(key)
        elif said and not asked and not _is_default(new, e) and not _given(e, said, new.start_date):
            out.append(key)
    return out


def summary(assumptions: Callable, scenario, keys: list[str]) -> list[str]:
    """Each kind of value once, such as "People: Cost per hour"."""
    return list(dict.fromkeys(name for key, name, _ in entries(assumptions(scenario)) if key in set(keys)))


def unknown_people(names: list[str], texts: list[str], known: set[str]) -> tuple[list[str], int]:
    """Names nobody gave, and how many people are only numbered, such as "Person 1"."""
    said = Said(texts)
    rest = [n for n in names if n not in known and not said.words(n)]
    stems = {n: m[1].casefold().strip() if (m := PLACEHOLDER.fullmatch(n.strip())) else None for n in rest}
    if len(set(stems.values()) - {None}) > 1:
        return rest, 0
    return [n for n in rest if stems[n] is None], sum(v is not None for v in stems.values())
