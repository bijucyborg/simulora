"""Solver variables and rules for work passing through steps. Uses minutes at each step, and parts.

Work is planned per shift, in order of start time. A product may pass through several steps in one shift, but never reach a
step in an earlier shift than the one before it. A product used inside another must be finished on an earlier day.
Queues within a shift are not modelled here; the simulation tests them.
"""
from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
from itertools import accumulate, pairwise

from engine.base import Build, Cushion, Goal, exact

from .schema import Done, Flow, Made, Work


def contribute(b: Build, me: Flow):
    f, m, slots = b.frame, b.m, b.frame.slots
    products = {p.id: p for p in me.products}
    most = _most(me)
    y = {(p.id, x.step_id, *slot): b.var(0, most[p.id]) for p in me.products for x in p.route for slot in slots}

    def through(product: str, step: str, day: int):
        return sum(y[product, step, d, sh] for d, sh in slots if d <= day)

    for s in me.steps:
        for slot in slots if s.minutes_per_shift else ():
            b.offer(("minutes", s.id, *slot), 1, s.minutes_per_shift)
    spare = Fraction(100 + me.spare_percent, 100)
    for p in me.products:
        for x in p.route:
            for slot in slots:
                b.use(("minutes", x.step_id, *slot), y[p.id, x.step_id, *slot], exact(x.minutes_per_unit) * spare)
        for before, after in pairwise(p.route):
            sums = [accumulate([y[p.id, x.step_id, *slot] for slot in slots]) for x in (after, before)]
            for later, earlier in zip(*sums, strict=True):
                m.add(later <= earlier)
        for u in p.uses:
            for d in range(f.days):
                b.use(("part", u.part_id, d), through(p.id, p.route[0].step_id, d), u.quantity)

    done = {o.id: b.var(0, o.quantity) for o in me.demand}

    def shipped(product: str, day: int):
        return sum(done[o.id] for o in me.demand if o.product_id == product and o.due_day <= day)

    for p in me.products:
        last = p.route[-1].step_id
        parents = [(q, c.quantity) for q in me.products for c in q.contains if c.product_id == p.id]
        for d in range(f.days):
            used = sum(n * through(q.id, q.route[0].step_id, d) for q, n in parents)
            m.add(p.in_stock + through(p.id, last, d) >= shipped(p.id, d) + used)
            if parents:  # what goes inside must have been finished the day before
                m.add(p.in_stock + through(p.id, last, d - 1) >= shipped(p.id, d - 1) + used)
    b.missing.append(sum(o.quantity - done[o.id] for o in me.demand))

    def goals() -> None:
        # What makes a plan sturdy: work finished one or two shifts before it is due, and people to spare until then.
        todo, owners = _todo(me)
        minutes, helped = defaultdict(float), defaultdict(set)
        for (product, day), units in todo.items():
            for x in products[product].route:
                minutes[x.step_id, day] += units * x.minutes_per_unit
                helped[x.step_id, day] |= owners[product, day]
            all_by_then = sum(n for (q, d), n in todo.items() if q == product and d <= day)
            final = max(i for i, slot in enumerate(slots) if slot[0] == day)
            for early in (1, 2):
                if final - early >= 0:
                    share = b.var(0, 1000)
                    last = products[product].route[-1].step_id
                    m.add(share * all_by_then <= 1000 * sum(y[product, last, *slot] for slot in slots[:final - early + 1]))
                    b.goals.append(Goal(share, 1, frozenset(owners[product, day])))
        unit = max(x.work_minutes for x in f.shifts)
        for step, day in minutes:
            required = sum(n for (s, d), n in minutes.items() if s == step and d <= day)
            b.cushions.append(Cushion(("minutes", step), day, required, unit, frozenset(helped[step, day])))

    b.later.append(goals)

    def read(value) -> Work:
        return Work(made=[Made(product_id=p, step_id=s, day=d, shift_id=sh, units=value(v))
                          for (p, s, d, sh), v in y.items() if value(v)],
                    demand=[Done(demand_id=o.id, asked=o.quantity, done=value(done[o.id])) for o in me.demand])
    return read


def _most(me: Flow) -> dict[str, int]:
    """Most units of each product that could ever be useful, counting use inside others."""
    memo: dict[str, int] = {}

    def need(product: str) -> int:
        if product not in memo:
            memo[product] = (sum(o.quantity for o in me.demand if o.product_id == product)
                             + sum(need(q.id) * c.quantity for q in me.products for c in q.contains if c.product_id == product))
        return memo[product]

    return {p.id: need(p.id) for p in me.products}


def _todo(me: Flow) -> tuple[dict, dict]:
    """Units to make by each day, after using up stock, and for which demand."""
    products, left = {p.id: p for p in me.products}, {p.id: p.in_stock for p in me.products}
    todo, owners = defaultdict(int), defaultdict(set)

    def add(product: str, units: int, day: int, demand: str) -> None:
        ready = min(left[product], units)
        left[product] -= ready
        if units > ready and day >= 0:
            todo[product, day] += units - ready
            owners[product, day].add(demand)
            for c in products[product].contains:
                add(c.product_id, (units - ready) * c.quantity, day - 1, demand)

    for o in sorted(me.demand, key=lambda o: o.due_day):
        add(o.product_id, o.quantity, o.due_day, o.id)
    return todo, owners
