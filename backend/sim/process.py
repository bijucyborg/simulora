"""Reusable process simulation: jobs queue at stations and staffed blocks work through them.

Times are minutes from the start of the plan. Knows nothing about any one industry.
"""
from __future__ import annotations

import itertools
import math
import random
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field

import simpy


@dataclass(frozen=True)
class Job:
    id: str
    route: tuple[tuple[str, float], ...]  # (station, labour minutes) in visiting order
    priority: float = 0                   # lower goes first
    release: float = 0
    needs: tuple[tuple[str, int], ...] = ()   # items taken from stock before starting
    yields: tuple[tuple[str, int], ...] = ()  # items put into stock when finished


@dataclass(frozen=True)
class Staff:
    """One person at one station for one stretch of time."""
    station: str
    start: float
    end: float
    productive: float = 1.0  # share of the stretch spent working, e.g. 0.94 with a break


@dataclass
class Outcome:
    finished: dict[str, float] = field(default_factory=dict)
    busy: dict[str, float] = field(default_factory=dict)
    staffed: dict[str, float] = field(default_factory=dict)
    mean_queue: dict[str, float] = field(default_factory=dict)
    waited: dict[str, float] = field(default_factory=dict)  # minutes each job spent in queues, once it was picked up


def run(jobs: list[Job], staff: list[Staff], *, rng: random.Random, variability: float = 0,
        stock: dict[str, int] | None = None, arrivals: Sequence[tuple[float, str, int]] = (), until: float | None = None) -> Outcome:
    """Simulate once. `variability` is the spread of work times relative to their average.
    `arrivals` are deliveries into stock: time, item, quantity."""
    env = simpy.Environment()
    end = until if until is not None else max((s.end for s in staff), default=0)
    stations = {st for j in jobs for st, _ in j.route} | {s.station for s in staff}
    queues = {st: simpy.PriorityStore(env) for st in stations}
    items = {i for j in jobs for i, _ in (*j.needs, *j.yields)}
    pool = {i: simpy.Container(env, init=(stock or {}).get(i, 0)) for i in items}
    out = Outcome(busy=defaultdict(float), staffed=defaultdict(float), waited=defaultdict(float))
    joined: dict[str, float] = {}
    waiting, area, changed = defaultdict(int), defaultdict(float), defaultdict(float)
    order = itertools.count()
    sigma = math.sqrt(math.log1p(variability**2))

    def count(station: str, change: int) -> None:
        area[station] += waiting[station] * (env.now - changed[station])
        changed[station] = env.now
        waiting[station] += change

    def join(job: Job, step: int, minutes: float) -> None:
        station = job.route[step][0]
        count(station, 1)
        joined[job.id] = env.now
        queues[station].put(simpy.PriorityItem((job.priority, next(order)), (job, step, minutes)))

    def arrive(job: Job, step: int) -> None:
        # Log-normal work times with the stated average.
        factor = rng.lognormvariate(-sigma**2 / 2, sigma) if sigma else 1
        join(job, step, job.route[step][1] * factor)

    def start(job: Job):
        if job.release:
            yield env.timeout(job.release)
        for item, quantity in job.needs:
            yield pool[item].get(quantity)
        arrive(job, 0)

    def work(person: Staff):
        yield env.timeout(person.start)
        out.staffed[person.station] += person.end - person.start
        queue = queues[person.station]
        leave = env.timeout(person.end - env.now)
        while env.now < person.end:
            request = queue.get()
            yield request | leave
            if not request.triggered:
                request.cancel()
                return
            job, step, minutes = request.value.item
            count(person.station, -1)
            began = env.now
            out.waited[job.id] += began - joined[job.id]
            finish = began + minutes / person.productive
            if finish > person.end:  # Home time: leave the rest for the next person.
                yield env.timeout(person.end - began)
                out.busy[person.station] += person.end - began
                join(job, step, minutes - (person.end - began) * person.productive)
                return
            yield env.timeout(finish - began)
            out.busy[person.station] += finish - began
            if step + 1 < len(job.route):
                arrive(job, step + 1)
            else:
                out.finished[job.id] = env.now
                for item, quantity in job.yields:
                    yield pool[item].put(quantity)

    def deliver(at: float, item: str, quantity: int):
        yield env.timeout(at)
        yield pool[item].put(quantity)

    for at, item, quantity in arrivals:
        if item in pool:
            env.process(deliver(at, item, quantity))
    for job in sorted(jobs, key=lambda j: (j.priority, j.release)):
        env.process(start(job))
    for person in staff:
        env.process(work(person))
    if end > 0:
        env.run(until=end + 1e-6)
    for station in stations:
        count(station, 0)
        out.mean_queue[station] = area[station] / end if end else 0
    return out
