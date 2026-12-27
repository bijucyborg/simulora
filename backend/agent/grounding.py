"""Finds numbers in a reply that came from nowhere.

A guard, not a proof: it shows that a number occurs in a tool result or in what the user wrote,
not that it is used for the right thing.
"""
from __future__ import annotations

import re

NUMBER = re.compile(r"(?<![\w.,-])[+-]?\d+(?:[.,'\u00a0\u202f ]\d{3})*(?:[.,]\d+)?(?![\w-]|[.,]\d)")
LIST_MARKER = re.compile(r"^\s*(?:#+\s*)?\d+[.)]\s", re.MULTILINE)


def readings(text: str) -> set[float]:
    """What a number may mean, given that 1.234 is one thing in English and another in German."""
    text = re.sub(r"['\u00a0\u202f +-]", "", text)
    out = set()
    for decimal, thousands in ((".", ","), (",", ".")):
        whole, _, rest = text.partition(decimal)
        if decimal in rest or thousands in rest:
            continue
        if thousands in whole and not re.fullmatch(rf"\d{{1,3}}(?:{re.escape(thousands)}\d{{3}})+", whole):
            continue
        out.add(float(whole.replace(thousands, "") + ("." + rest if rest else "")))
    return out


def known_numbers(texts: list[str]) -> set[float]:
    known: set[float] = set()
    for text in texts:
        for match in NUMBER.findall(text):
            known |= readings(match)
        known |= {float(d) for d in re.findall(r"\d+(?:\.\d+)?", text)}  # also inside ids and dates
        known |= {float(d) for d in re.findall(r"\d+", text)}
    return known


def unfounded(reply: str, texts: list[str]) -> list[str]:
    known = known_numbers(texts)
    missing = []
    for match in NUMBER.findall(LIST_MARKER.sub("", reply)):
        if match.strip().lstrip("+-") in ("0", "1", "2"):  # "two options", "one of them"
            continue
        digits = re.search(r"[.,](\d+)$", match)
        places = len(digits[1]) if digits else 0
        if not any(abs(r - k) < 1e-9 or round(k, min(places, 6)) == r for r in readings(match) for k in known):
            missing.append(match.strip())
    return list(dict.fromkeys(missing))


def count_numbers(reply: str) -> int:
    """How many different numbers `unfounded` looks for in a reply."""
    return len({m.strip() for m in NUMBER.findall(LIST_MARKER.sub("", reply)) if m.strip().lstrip("+-") not in ("0", "1", "2")})
