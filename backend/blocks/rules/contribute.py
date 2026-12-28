"""Extra limits on who is there. Works on whatever any other block says about who is where."""
from __future__ import annotations

from collections import defaultdict
from itertools import combinations, pairwise

from engine.base import Build

from .schema import Nothing, Rules


def contribute(b: Build, me: Rules):
    for r in me.rules:
        if b.relax == f"rules.{r.id}":
            continue
        slots = defaultdict(list)  # person: (day, shift): variables
        for (person, day, shift, place), v in b.works.items():
            if ((not r.people or person in r.people) and (not r.place_ids or place in r.place_ids)
                    and (not r.shift_ids or shift in r.shift_ids) and (not r.days or day in r.days)):
                slots[person, day, shift].append(v)
        people = r.people or sorted({p for p, _, _ in slots})
        times = sorted({(d, sh) for _, d, sh in slots})
        there = {(p, t): sum(slots[p, *t]) for p in people for t in times}
        for p in people:
            total = sum(there[p, t] for t in times)
            if r.kind == "never":
                b.m.add(total == 0)
            elif r.kind == "at_most":
                b.m.add(total <= r.count)
            elif r.kind == "at_least":
                b.m.add(total >= r.count)
        for t in times:
            if r.kind == "together":
                for p, q in pairwise(people):
                    b.m.add(there[p, t] == there[q, t])
            elif r.kind == "apart":
                for p, q in combinations(people, 2):
                    b.m.add(there[p, t] + there[q, t] <= 1)
    return lambda value: Nothing()
