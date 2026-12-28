"""Solver variables and rules for people. Offers the minutes they work at each place."""
from __future__ import annotations

from collections import defaultdict

from engine.base import Build, Goal

from .schema import Assignment, Gap, People, Roster


def contribute(b: Build, me: People):
    f, m, relax = b.frame, b.m, b.relax
    shifts, slots = f.shift, f.slots
    needs = {(n.id, d, sh): n for n in me.needs for d, sh in slots
             if d in (n.days or range(f.days)) and sh in (n.shift_ids or shifts)}
    useful = {k[1] for k in b.uses if k[0] == "minutes"} | {n.place_id for n in me.needs}

    by_slot, by_place = defaultdict(list), defaultdict(list)
    for p in me.people:
        for d, sh in slots:
            if d in p.unavailable_days:
                continue
            for place in (x.id for x in me.places):
                if place in useful and (relax == "people.skills" or place in p.skills):
                    v = b.works[p.id, d, sh, place] = m.new_bool_var(f"{p.id}_{d}_{sh}_{place}")
                    b.vars.append(v)
                    by_slot[p.id, d, sh].append(v)
                    by_place[d, sh, place].append(v)

    paid = {}
    longest = f.days * max(x.work_minutes for x in f.shifts)
    for p in me.people:
        on = {slot: sum(by_slot[p.id, *slot]) for slot in slots if by_slot[p.id, *slot]}
        day_on = {d: sum(v for (dd, _), v in on.items() if dd == d) for d in range(f.days)}
        for v in day_on.values():
            m.add(v <= 1)
        # Overlaps are always forbidden; the rest rule widens the required gap.
        gap = 0 if relax == "people.rest" else me.min_rest_minutes
        mine = list(on)
        for i, first in enumerate(mine):
            for second in mine[i + 1:]:
                if first[0] != second[0] and f.begin(second) < f.end(first) + gap:
                    m.add(on[first] + on[second] <= 1)
        paid[p.id] = sum(v * shifts[sh].work_minutes for (_, sh), v in on.items())
        if relax != "people.weekly_hours":
            for start in range(0, f.days, 7):
                m.add(sum(v * shifts[sh].work_minutes for (d, sh), v in on.items() if start <= d < start + 7)
                      <= p.max_weekly_minutes)
        if relax != "people.days_per_week":
            for start in range(max(1, f.days - 6)):
                m.add(sum(day_on[d] for d in range(start, min(start + 7, f.days))) <= me.max_days_per_week)

    if relax != "people.seats":
        for place in me.places:
            for slot in slots if place.id in useful else ():  # shifts that overlap in time share the same places
                t = f.begin(slot)
                present = [v for other in slots if f.begin(other) <= t < f.end(other) for v in by_place[*other, place.id]]
                if len(present) > place.seats:
                    m.add(sum(present) <= place.seats)

    for (d, sh, place), there in by_place.items():
        b.offer(("minutes", place, d, sh), sum(there), shifts[sh].work_minutes)
    gaps = {}
    for (need, d, sh), n in needs.items():
        there = sum(by_place[d, sh, n.place_id])
        gaps[need, d, sh] = short = b.var(0, n.people)
        m.add(there + short >= n.people)
        b.missing.append(short)

    def goals() -> None:
        for (need, d, sh), n in needs.items():
            extra = b.var(-n.people, 1)
            m.add(extra <= sum(by_place[d, sh, n.place_id]) - n.people)
            b.goals.append(Goal(extra, 300, frozenset([need]), (n.place_id, d)))

    b.later.append(goals)

    b.cost60.append(sum(p.hourly_cost_cents * paid[p.id] for p in me.people))
    # People who are in early can still catch up. Weighting the work instead does not help: on the day, people simply
    # start whatever is waiting, so only who is there makes a difference.
    position = {slot: i for i, slot in enumerate(slots)}
    b.untidy.append(sum(position[d, sh] * v for (_, d, sh, _), v in b.works.items()))
    if me.fairness_cents_per_hour and len(me.people) > 1:
        high, low = b.var(0, longest), b.var(0, longest)
        for v in paid.values():
            m.add(v <= high)
            m.add(v >= low)
        unfair = b.var(0, longest * me.fairness_cents_per_hour // 60 + 1)
        m.add(60 * unfair >= me.fairness_cents_per_hour * (high - low))
        b.untidy.append(unfair)

    def read(value) -> Roster:
        rates = {p.id: p.hourly_cost_cents for p in me.people}
        there = [Assignment(person_id=p, day=d, shift_id=sh, place_id=place)
                 for (p, d, sh, place), v in b.works.items() if value(v)]
        return Roster(
            assignments=there, cost_cents=round(sum(rates[a.person_id] * shifts[a.shift_id].work_minutes for a in there) / 60),
            gaps=[Gap(need_id=n, day=d, shift_id=sh, missing=value(v)) for (n, d, sh), v in gaps.items() if value(v)])
    return read
