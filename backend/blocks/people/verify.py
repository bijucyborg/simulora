"""Checks a roster against every rule for people. Shares no code with contribute.py."""
from __future__ import annotations

from collections import Counter, defaultdict
from fractions import Fraction
from itertools import pairwise

from engine.base import Ledger

from .schema import People, Roster


def verify(problem, me: People, mine: Roster, ledger: Ledger) -> list[str]:
    errors: list[str] = []
    f = problem.frame
    shifts, people, places = f.shift, {p.id: p for p in me.people}, {x.id: x for x in me.places}

    def span(a):
        start = a.day * 1440 + shifts[a.shift_id].start_minute
        return start, start + shifts[a.shift_id].duration_minutes

    rosters = defaultdict(list)
    for a in mine.assignments:
        rosters[a.person_id].append(a)
        if a.place_id not in people[a.person_id].skills:
            errors.append(f"{a.person_id} is not trained for {a.place_id}")
        if a.day in people[a.person_id].unavailable_days or not 0 <= a.day < f.days:
            errors.append(f"{a.person_id} is not available on day {a.day}")
        ledger.offered["minutes", a.place_id, a.day, a.shift_id] += (
            shifts[a.shift_id].duration_minutes - shifts[a.shift_id].break_minutes)
        ledger.works.add((a.person_id, a.day, a.shift_id, a.place_id))
    ledger.words["minutes"] = lambda k: f"{k[1]} is given more work than it has people for on day {k[2]}, {k[3]}"

    for person, roster in rosters.items():
        roster.sort(key=span)
        for before, after in pairwise(roster):
            if before.day == after.day:
                errors.append(f"{person} has two shifts on day {before.day}")
            elif span(after)[0] - span(before)[1] < me.min_rest_minutes:
                errors.append(f"{person} rests too little before day {after.day}")
        weeks = Counter()
        for a in roster:
            weeks[a.day // 7] += shifts[a.shift_id].duration_minutes - shifts[a.shift_id].break_minutes
        if any(v > people[person].max_weekly_minutes for v in weeks.values()):
            errors.append(f"{person} exceeds weekly hours")
        days = {a.day for a in roster}
        if any(len(days & set(range(d, d + 7))) > me.max_days_per_week for d in range(f.days)):
            errors.append(f"{person} works too many days in seven")

    for a in mine.assignments:  # occupancy can only peak when somebody starts
        t = span(a)[0]
        if sum(b.place_id == a.place_id and span(b)[0] <= t < span(b)[1] for b in mine.assignments) > places[a.place_id].seats:
            errors.append(f"{a.place_id} is overcrowded on day {a.day}")

    there = Counter((a.place_id, a.day, a.shift_id) for a in mine.assignments)
    told = Counter({(g.need_id, g.day, g.shift_id): g.missing for g in mine.gaps})
    for n in me.needs:
        for day in n.days or range(f.days):
            for shift in n.shift_ids or shifts:
                short = max(0, n.people - there[n.place_id, day, shift])
                if short != told[n.id, day, shift]:
                    errors.append(f"{n.id} lacks {short} people on day {day}, {shift}, but the plan says {told[n.id, day, shift]}")
    cost = sum(Fraction(people[a.person_id].hourly_cost_cents
                        * (shifts[a.shift_id].duration_minutes - shifts[a.shift_id].break_minutes), 60) for a in mine.assignments)
    if abs(cost - mine.cost_cents) > 1:
        errors.append(f"labour cost should be {float(cost):.0f}, not {mine.cost_cents}")
    return errors


def checked(problem, me: People, mine: Roster) -> list[tuple[str, int]]:
    who, n = problem.word("person"), len(mine.assignments)
    people = len({a.person_id for a in mine.assignments})
    out = [(f"Every {who} is trained for the place they work at", n), ("Nobody works on a day off", n),
           ("One shift a day at most, with enough rest in between", people), ("Nobody exceeds their weekly hours or days", people),
           ("No place has more people than it has room for", n), ("The labour cost adds up", n)]
    if me.needs:
        out.append(("Every shift with too few people is reported", sum(
            len(x.days or range(problem.frame.days)) * len(x.shift_ids or problem.frame.shifts) for x in me.needs)))
    return out
