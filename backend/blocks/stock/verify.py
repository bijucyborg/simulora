from __future__ import annotations

from collections import Counter

from engine.base import Ledger

from .schema import Nothing, Stock


def verify(problem, me: Stock, mine: Nothing, ledger: Ledger) -> list[str]:
    for part in me.parts:
        left, coming = part.on_hand, Counter()
        for x in part.deliveries:
            coming[x.day] += x.quantity
        for day in range(problem.frame.days):
            left += coming[day]
            ledger.offered["part", part.id, day] = left
    ledger.words["part"] = lambda k: f"{k[1]} is used on day {k[2]} before enough has arrived"
    return []


def checked(problem, me: Stock, mine: Nothing) -> list[tuple[str, int]]:
    return [("No part is used before it has arrived", len(me.parts))] if me.parts else []
