"""Checks the planned work. Shares no code with contribute.py."""
from __future__ import annotations

from collections import Counter
from fractions import Fraction

from engine.base import Ledger

from .schema import Flow, Work


def verify(problem, me: Flow, mine: Work, ledger: Ledger) -> list[str]:
    errors: list[str] = []
    f = problem.frame
    made = Counter()
    for x in mine.made:
        if x.units < 0 or not 0 <= x.day < f.days:
            errors.append("impossible amount of work")
        made[x.product_id, x.step_id, x.day, x.shift_id] += x.units
    in_order = sorted(f.shifts, key=lambda x: (x.start_minute, x.duration_minutes, x.id))
    for p in me.products:
        for x in p.route:
            for day in range(f.days):
                for shift in f.shifts:
                    ledger.used["minutes", x.step_id, day, shift.id] += (
                        Fraction(str(x.minutes_per_unit)) * made[p.id, x.step_id, day, shift.id]
                        * Fraction(100 + me.spare_percent, 100))
    for s in me.steps:
        for day in range(f.days):
            for shift in f.shifts:
                ledger.offered["minutes", s.id, day, shift.id] += s.minutes_per_shift

    done = {x.demand_id: x.done for x in mine.demand}
    stock, progress = {p.id: p.in_stock for p in me.products}, Counter()
    for day in range(f.days):
        for p in me.products:  # what goes inside must already be in stock this morning
            units = sum(made[p.id, p.route[0].step_id, day, x.id] for x in f.shifts)
            for c in p.contains:
                stock[c.product_id] -= units * c.quantity
            for u in p.uses:
                for later in range(day, f.days):
                    ledger.used["part", u.part_id, later] += units * u.quantity
        for p in me.products:
            if stock[p.id] < 0:
                errors.append(f"{p.id} is used on day {day} before enough are finished")
            for shift in in_order:
                previous = None
                for x in p.route:
                    progress[p.id, x.step_id] += made[p.id, x.step_id, day, shift.id]
                    if previous is not None and progress[p.id, x.step_id] > progress[p.id, previous]:
                        errors.append(f"{p.id} reaches {x.step_id} before {previous} on day {day}, {shift.id}")
                    previous = x.step_id
            stock[p.id] += sum(made[p.id, p.route[-1].step_id, day, x.id] for x in f.shifts)
        for o in me.demand:
            if o.due_day == day:
                stock[o.product_id] -= done.get(o.id, 0)
                if stock[o.product_id] < 0:
                    errors.append(f"{o.id} is reported complete but {o.product_id} is short")
    for o in me.demand:
        if not 0 <= done.get(o.id, -1) <= o.quantity:
            errors.append(f"{o.id} has an impossible completed quantity")
    return errors


def checked(problem, me: Flow, mine: Work) -> list[tuple[str, int]]:
    f = problem.frame
    return [("No shift is given more work than it can do", len(me.steps) * f.days * len(f.shifts)),
            ("Work passes through the steps in the right order", len(me.products)),
            ("Everything asked for is counted correctly, and nothing is used before it is there", len(me.demand))]
