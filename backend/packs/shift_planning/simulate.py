"""Stress-test a roster: what if people are absent and packing times vary?

People take the most urgent waiting batch at their station, so the test follows the
roster but not the planned daily quantities.
"""
from __future__ import annotations

import math
import random
from collections import Counter

from pydantic import Field

from sim.process import Job, Staff, run

from .schema import Model, Plan, Scenario

PART = "part:"  # keeps part ids apart from kit ids


class Settings(Model):
    runs: int = Field(default=200, ge=1, le=5000)
    absence_rate: float = Field(default=0.05, ge=0, le=1, description="Chance a person misses a planned shift")
    variability: float = Field(default=0.2, ge=0, le=2, description="Spread of packing times around the average")
    batch_size: int = Field(default=10, ge=1)
    seed: int = 1


class StationLoad(Model):
    station_id: str
    busy_share: float
    average_waiting_batches: float


class Reliability(Model):
    runs: int
    all_on_time: float = Field(description="Share of runs in which every planned order was on time")
    order_on_time: dict[str, float]
    stations: list[StationLoad]
    bottleneck: str | None


def _jobs(s: Scenario, plan: Plan, batch: int) -> tuple[dict[str, list[str]], list[Job], dict[str, int]]:
    """Turn planned orders, and the kits inside them, into batches of work."""
    kits = {k.id: k for k in s.kits}
    left = {k.id: k.initial_stock for k in s.kits}
    parts_stock: Counter[str] = Counter()
    jobs: list[Job] = []
    by_order: dict[str, list[str]] = {}

    def make(kit_id: str, quantity: int, due: int, order_id: str, as_part: bool) -> None:
        kit = kits[kit_id]
        stocked = min(left[kit_id], quantity)
        left[kit_id] -= stocked
        if as_part:
            parts_stock[kit_id] += stocked
        todo = quantity - stocked
        for c in kit.components:
            if todo:
                make(c.kit_id, todo * c.quantity, due - 1, order_id, True)
        for n in range(math.ceil(todo / batch)):
            units = min(batch, todo - n * batch)
            jobs.append(Job(
                id=f"{order_id}/{kit_id}/{len(jobs)}", priority=due,
                route=tuple((x.station_id, x.minutes_per_unit * units) for x in kit.steps),
                needs=(*((c.kit_id, c.quantity * units) for c in kit.components),
                       *((PART + n.material_id, n.quantity * units) for n in kit.materials)),
                yields=((kit_id, units),) if as_part else ()))
            if not as_part:
                by_order[order_id].append(jobs[-1].id)

    completed = {r.order_id: r.completed for r in plan.orders}
    for o in sorted(s.orders, key=lambda o: o.due_day):
        by_order[o.id] = []
        make(o.kit_id, completed.get(o.id, 0), o.due_day, o.id, False)
    return by_order, jobs, dict(parts_stock)


def simulate(s: Scenario, plan: Plan, settings: Settings | None = None) -> Reliability:
    settings = settings or Settings()
    shifts = {x.id: x for x in s.shifts}
    by_order, jobs, stock = _jobs(s, plan, settings.batch_size)
    stock |= {PART + m.id: m.on_hand for m in s.materials}
    arrivals = [(r.day * 1440, PART + m.id, r.quantity) for m in s.materials for r in m.receipts]
    staff = []
    for a in plan.assignments:
        shift = shifts[a.shift_id]
        start = a.day * 1440 + shift.start_minute
        staff.append(Staff(a.station_id, start, start + shift.duration_minutes,
                           shift.work_minutes / shift.duration_minutes))
    day_end = max(x.start_minute + x.duration_minutes for x in s.shifts)
    deadline = {o.id: o.due_day * 1440 + day_end + 1e-6 for o in s.orders}

    hits: Counter[str] = Counter()
    busy, staffed, queue = Counter(), Counter(), Counter()
    perfect = 0
    for i in range(settings.runs):
        rng = random.Random(f"{settings.seed}/{i}")
        present = [p for p in staff if rng.random() >= settings.absence_rate]
        result = run(jobs, present, rng=rng, variability=settings.variability, stock=stock, arrivals=arrivals)
        on_time = [o for o, ids in by_order.items()
                   if all(result.finished.get(j, math.inf) <= deadline[o] for j in ids)]
        hits.update(on_time)
        perfect += len(on_time) == len(by_order)
        busy.update(result.busy)
        staffed.update(result.staffed)
        queue.update(result.mean_queue)

    loads = [StationLoad(station_id=x.id, busy_share=round(busy[x.id] / staffed[x.id], 3),
                         average_waiting_batches=round(queue[x.id] / settings.runs, 1))
             for x in s.stations if staffed[x.id]]
    return Reliability(
        runs=settings.runs, all_on_time=perfect / settings.runs,
        order_on_time={o: hits[o] / settings.runs for o in by_order}, stations=loads,
        bottleneck=max(loads, key=lambda x: x.busy_share).station_id if loads else None)


def varied(settings: Settings) -> list[str]:
    return [f"Each person misses a shift with a chance of {settings.absence_rate:.0%}",
            f"Every piece of work takes longer or shorter, by about {settings.variability:.0%}"]
