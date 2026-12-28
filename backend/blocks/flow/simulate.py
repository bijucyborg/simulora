"""Turns planned work into batches that queue at the steps. The simulation follows who is there, not the planned amounts."""
from __future__ import annotations

import math
from collections import Counter

from engine.base import Scene
from sim.process import Job, Staff

from .schema import Flow, Work

PART = "part:"  # keeps part ids apart from product ids


def _turns(problem, products: dict, mine: Work) -> dict[str, list[tuple[int, int]]]:
    """For each product: how many units the plan has finished by the end of each shift."""
    place = {slot: i for i, slot in enumerate(problem.frame.slots)}
    out: dict[str, list[tuple[int, int]]] = {}
    for m in sorted(mine.made, key=lambda m: place[m.day, m.shift_id]):
        if products[m.product_id].route[-1].step_id == m.step_id:
            so_far = out.setdefault(m.product_id, [])
            so_far.append(((so_far[-1][0] if so_far else 0) + m.units, place[m.day, m.shift_id]))
    return out


def simulate(problem, me: Flow, mine: Work, scene: Scene) -> None:
    f, products = problem.frame, {p.id: p for p in me.products}
    left = {p.id: p.in_stock for p in me.products}
    by_demand: dict[str, list[str]] = {}
    turns = _turns(problem, products, mine) if scene.follow else {}
    given: Counter[str] = Counter()

    def make(product: str, units: int, due: int, demand: str, inside: bool) -> None:
        p = products[product]
        ready = min(left[product], units)
        left[product] -= ready
        if inside:
            scene.stock[product] += ready
        todo = units - ready
        for c in p.contains:
            if todo:
                make(c.product_id, todo * c.quantity, due - 1, demand, True)
        for n in range(math.ceil(todo / scene.batch)):
            size = min(scene.batch, todo - n * scene.batch)
            turn = next((i for upto, i in turns.get(product, ()) if given[product] < upto), len(f.slots))
            given[product] += size
            scene.jobs.append(Job(
                id=f"{demand}/{product}/{len(scene.jobs)}", priority=turn + due / 1000 if scene.follow else due,
                route=tuple((x.step_id, x.minutes_per_unit * size) for x in p.route),
                needs=(*((c.product_id, c.quantity * size) for c in p.contains),
                       *((PART + u.part_id, u.quantity * size) for u in p.uses)),
                yields=((product, size),) if inside else ()))
            if not inside:
                by_demand[demand].append(scene.jobs[-1].id)

    done = {x.demand_id: x.done for x in mine.demand}
    for o in sorted(me.demand, key=lambda o: o.due_day):
        by_demand[o.id] = []
        make(o.product_id, done.get(o.id, 0), o.due_day, o.id, False)
    for o in me.demand:
        limit = o.due_day * 1440 + f.day_end + 1e-6

        def on_time(result, _, ids=by_demand[o.id], limit=limit) -> bool:
            return all(result.finished.get(j, math.inf) <= limit for j in ids)

        scene.outcomes[o.id] = on_time
        scene.due[o.id] = o.due_day
    for s in me.steps:
        for d, sh in f.slots if s.minutes_per_shift else ():
            length, start = f.shift[sh].duration_minutes, f.begin((d, sh))
            n = math.ceil(s.minutes_per_shift / length)
            scene.staff += [(Staff(s.id, start, start + length, s.minutes_per_shift / length / n), d, False)] * n

