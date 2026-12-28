"""Independent check of a plan against every hard rule. Shares no code with the solver parts of the building blocks."""
from __future__ import annotations

from collections import Counter, defaultdict
from fractions import Fraction
from itertools import pairwise

from blocks.rules.verify import say
from engine.verify import verify as verify_blocks

from .convert import to_plan, to_problem
from .schema import Plan, Scenario


def verify(s: Scenario, plan: Plan) -> list[str]:
    errors: list[str] = []
    shifts = {x.id: x for x in s.shifts}
    stations = {x.id: x for x in s.stations}
    workers = {x.id: x for x in s.workers}

    def span(a):
        start = a.day * 1440 + shifts[a.shift_id].start_minute
        return start, start + shifts[a.shift_id].duration_minutes

    rosters = defaultdict(list)
    for a in plan.assignments:
        rosters[a.worker_id].append(a)
        if a.station_id not in workers[a.worker_id].skills:
            errors.append(f"{a.worker_id} is not trained for {a.station_id}")
        if a.day in workers[a.worker_id].unavailable_days or not 0 <= a.day < s.days:
            errors.append(f"{a.worker_id} is not available on day {a.day}")

    for worker_id, roster in rosters.items():
        roster.sort(key=span)
        for before, after in pairwise(roster):
            if before.day == after.day:
                errors.append(f"{worker_id} has two shifts on day {before.day}")
            elif span(after)[0] - span(before)[1] < s.rules.min_rest_minutes:
                errors.append(f"{worker_id} rests too little before day {after.day}")
        week_minutes = Counter()
        for a in roster:
            week_minutes[a.day // 7] += shifts[a.shift_id].duration_minutes - shifts[a.shift_id].break_minutes
        if any(v > workers[worker_id].max_weekly_minutes for v in week_minutes.values()):
            errors.append(f"{worker_id} exceeds weekly hours")
        days = {a.day for a in roster}
        if any(len(days & set(range(d, d + 7))) > s.rules.max_days_per_week for d in range(s.days)):
            errors.append(f"{worker_id} works too many days in seven")

    for a in plan.assignments:  # Occupancy can only peak when somebody starts.
        t = span(a)[0]
        here = sum(1 for b in plan.assignments if b.station_id == a.station_id and span(b)[0] <= t < span(b)[1])
        if here > stations[a.station_id].seats:
            errors.append(f"{a.station_id} is overcrowded on day {a.day}")

    made = Counter()
    for p in plan.production:
        if p.units < 0:
            errors.append("negative production")
        made[p.kit_id, p.station_id, p.day, p.shift_id] += p.units
    for station_id in stations:
        for day, shift in ((d, x) for d in range(s.days) for x in s.shifts):
            have = sum(shift.duration_minutes - shift.break_minutes for a in plan.assignments
                       if (a.station_id, a.day, a.shift_id) == (station_id, day, shift.id))
            want = sum(Fraction(str(step.minutes_per_unit)) * made[k.id, station_id, day, shift.id]
                       for k in s.kits for step in k.steps if step.station_id == station_id)
            if want * (100 + s.rules.slack_percent) > have * 100:
                errors.append(f"{station_id} is given more work than it has people for on day {day}")

    completed = {r.order_id: r.completed for r in plan.orders}
    finished = Counter()
    stock = {k.id: k.initial_stock for k in s.kits}
    progress = Counter()
    for day in range(s.days):
        for k in s.kits:  # Components must already be in stock this morning.
            units = sum(made[k.id, k.steps[0].station_id, day, x.id] for x in s.shifts)
            for c in k.components:
                stock[c.kit_id] -= units * c.quantity
        for k in s.kits:
            if stock[k.id] < 0:
                errors.append(f"{k.id} is used on day {day} before enough are finished")
            for shift in sorted(s.shifts, key=lambda x: (x.start_minute, x.duration_minutes, x.id)):
                previous = None
                for step in k.steps:
                    progress[k.id, step.station_id] += made[k.id, step.station_id, day, shift.id]
                    if previous is not None and progress[k.id, step.station_id] > progress[k.id, previous]:
                        errors.append(f"{k.id} reaches {step.station_id} before {previous} on day {day}, {shift.id}")
                    previous = step.station_id
            out = sum(made[k.id, k.steps[-1].station_id, day, x.id] for x in s.shifts)
            finished[k.id] += out
            stock[k.id] += out
        for o in s.orders:
            if o.due_day == day:
                stock[o.kit_id] -= completed.get(o.id, 0)
                if stock[o.kit_id] < 0:
                    errors.append(f"order {o.id} is reported complete but {o.kit_id} is short")

    for part in s.materials:
        left, due_in = part.on_hand, Counter()
        for r in part.receipts:
            due_in[r.day] += r.quantity
        for day in range(s.days):
            left += due_in[day]
            for k in s.kits:
                started = sum(made[k.id, k.steps[0].station_id, day, x.id] for x in s.shifts)
                left -= started * sum(n.quantity for n in k.materials if n.material_id == part.id)
            if left < 0:
                errors.append(f"{part.id} is used on day {day} before enough has arrived")

    for o in s.orders:
        if not 0 <= completed.get(o.id, -1) <= o.quantity:
            errors.append(f"order {o.id} has an impossible completed quantity")
    if plan.unmet_units != sum(o.quantity - completed.get(o.id, 0) for o in s.orders):
        errors.append("unmet total does not match the orders")
    cost = sum(Fraction(workers[a.worker_id].hourly_cost_cents
                        * (shifts[a.shift_id].duration_minutes - shifts[a.shift_id].break_minutes), 60)
               for a in plan.assignments)
    if abs(cost - plan.labour_cost_cents) > 1:
        errors.append(f"labour cost should be {float(cost):.0f}, not {plan.labour_cost_cents}")
    # A second opinion, which also knows the extra rules. Both often find the same mistake: name it once.
    return list(dict.fromkeys(errors + verify_blocks(to_problem(s), to_plan(s, plan))))


def checked(s: Scenario, plan: Plan) -> list[tuple[str, int]]:
    """What verify looks at, in plain words, with how many cases of each this plan has."""
    people, shifts = len({a.worker_id for a in plan.assignments}), len(plan.assignments)
    out = [
        ("Everyone is trained for the station they work at", shifts),
        ("Nobody works on a day off", shifts),
        ("One shift a day at most, with enough rest in between", people),
        ("Nobody exceeds their weekly hours or days", people),
        ("No station has more people than places", shifts),
        ("No shift is given more work than its people can do", len(s.stations) * s.days * len(s.shifts)),
        ("Work passes through the stations in the right order", len(s.kits)),
        ("Every order is counted correctly, and nothing is used before it is there", len(s.orders)),
    ]
    if s.materials:
        out.append(("No part is used before it has arrived", len(s.materials)))
    problem = to_problem(s)
    return [*out, ("The labour cost adds up", shifts), *((say(problem, r), 1) for r in s.extra_rules)]
