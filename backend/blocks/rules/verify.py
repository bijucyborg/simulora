"""Checks the extra rules, and says them in words. Shares no code with contribute.py."""
from __future__ import annotations

from collections import Counter

from engine.base import Ledger

from .schema import Nothing, Rule, Rules


def _names(problem) -> tuple[dict, dict]:
    block = problem.blocks.get("people")
    return ({p.id: p.name for p in block.people}, {x.id: x.name for x in block.places}) if block else ({}, {})


def say(problem, r: Rule) -> str:
    people, places = _names(problem)
    who = " and ".join(people.get(p, p) for p in r.people) or "everybody"
    what = " or ".join(problem.frame.shift[s].name if s in problem.frame.shift else s for s in r.shift_ids)
    where = " or ".join(places.get(x, x) for x in r.place_ids)
    limits = (f" in {what}" if what else "") + (f" at {where}" if where else "") + (
        " on " + ", ".join(f"day {d + 1}" for d in r.days) if r.days else "")
    return {"never": f"Never work{limits}: {who}", "at_most": f"At most {r.count} shifts{limits} each: {who}",
            "at_least": f"At least {r.count} shifts{limits} each: {who}", "together": f"Always in the same shifts{limits}: {who}",
            "apart": f"Never in the same shift{limits}: {who}"}[r.kind]


def validate(problem, me: Rules) -> list[str]:
    if not me.rules:
        return []
    if "people" not in problem.blocks:
        return ["Extra rules need people to apply to."]
    people, places = _names(problem)
    out = [f"The rule id '{i}' is used {n} times. Each needs its own id."
           for i, n in Counter(r.id for r in me.rules).items() if n > 1]
    for r in me.rules:
        for given, known, what in ((r.people, people, "person"), (r.place_ids, places, "place"),
                                   (r.shift_ids, problem.frame.shift, "shift")):
            out += [f"The rule '{r.id}' names the {what} '{x}', which does not exist." for x in given if x not in known]
        if any(not 0 <= d < problem.frame.days for d in r.days):
            out.append(f"The rule '{r.id}' names a day outside the plan.")
        if r.kind in ("together", "apart") and len(set(r.people)) < 2:
            out.append(f"The rule '{r.id}' needs at least two people.")
        if r.kind == "never" and not (r.people or r.place_ids or r.shift_ids or r.days):
            out.append(f"The rule '{r.id}' would forbid all work.")
    return out


def verify(problem, me: Rules, mine: Nothing, ledger: Ledger) -> list[str]:
    broken = []
    people, _ = _names(problem)
    for r in me.rules:
        hits = {(p, d, sh) for p, d, sh, place in ledger.works
                if (not r.people or p in r.people) and (not r.place_ids or place in r.place_ids)
                and (not r.shift_ids or sh in r.shift_ids) and (not r.days or d in r.days)}
        who = r.people or list(people)
        shifts = {p: {(d, sh) for q, d, sh in hits if q == p} for p in who}
        same_time = Counter(t for own in shifts.values() for t in own)
        fine = {"never": not hits, "at_most": all(len(x) <= r.count for x in shifts.values()),
                "at_least": all(len(x) >= r.count for x in shifts.values()),
                "together": len({frozenset(x) for x in shifts.values()}) <= 1,
                "apart": all(n <= 1 for n in same_time.values())}[r.kind]
        if not fine:
            broken.append(f"the rule '{r.id}' is broken")
    return broken


def checked(problem, me: Rules, mine: Nothing) -> list[tuple[str, int]]:
    return [(say(problem, r), 1) for r in me.rules]
