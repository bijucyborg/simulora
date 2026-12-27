"""Stress-test a load plan: what if cartons arrive late, loading varies and transport is delayed?

Loading uses the shared process simulation: each container is a job and each dock a worker.
"""
from __future__ import annotations

import random
from collections import Counter

from pydantic import Field

from sim.process import Job, Staff, run

from .schema import Model, Plan, Scenario


class Settings(Model):
    runs: int = Field(default=200, ge=1, le=5000)
    late_chance: float = Field(default=0.2, ge=0, le=1, description="Chance the cartons for a container are late")
    mean_late_minutes: int = Field(default=240, ge=0)
    variability: float = Field(default=0.25, ge=0, le=2, description="Spread of loading times around the average")
    transport_delays: bool = True
    seed: int = 1


class Reliability(Model):
    runs: int
    all_on_time: float = Field(description="Share of runs in which every loaded container arrived on time")
    container_on_time: dict[str, float]
    missed_departure: dict[str, float]
    dock_busy_share: float


def simulate(s: Scenario, plan: Plan, settings: Settings | None = None) -> Reliability:
    settings = settings or Settings()
    pallets = {p.id: p for p in plan.pallets}
    services = {x.id: x for x in s.services}
    d = s.docks
    ready = {c.id: max(pallets[q.pallet_id].ready_minute for q in c.placements) for c in plan.containers}
    due = {c.id: min(pallets[q.pallet_id].due_minute for q in c.placements) for c in plan.containers}
    last = max((services[c.service_id].departs_minute for c in plan.containers), default=0)
    staff = [Staff("dock", day * 1440 + d.open_minute, day * 1440 + d.close_minute)
             for day in range(last // 1440 + 1) for _ in range(d.count)]

    on_time, missed = Counter(), Counter()
    perfect, busy, staffed = 0, 0.0, 0.0
    for i in range(settings.runs):
        rng = random.Random(f"{settings.seed}/{i}")
        jobs = []
        for c in plan.containers:
            late = rng.random() < settings.late_chance and settings.mean_late_minutes
            release = ready[c.id] + (rng.expovariate(1 / settings.mean_late_minutes) if late else 0)
            jobs.append(Job(
                id=c.id, release=release, priority=services[c.service_id].departs_minute,
                route=(("dock", d.minutes_per_container + d.minutes_per_pallet * len(c.placements)),)))
        result = run(jobs, staff, rng=rng, variability=settings.variability, until=last)
        good = 0
        delays = {  # one delay per departure: containers on the same sailing arrive together
            x.id: rng.expovariate(1 / x.mean_delay_minutes) if settings.transport_delays and x.mean_delay_minutes else 0
            for x in s.services}
        for c in plan.containers:
            x = services[c.service_id]
            if result.finished.get(c.id, float("inf")) > x.departs_minute - d.cutoff_minutes + 1e-6:
                missed[c.id] += 1
                continue
            if x.arrives_minute + delays[x.id] <= due[c.id]:
                on_time[c.id] += 1
                good += 1
        perfect += good == len(plan.containers)
        busy += result.busy.get("dock", 0)
        staffed += result.staffed.get("dock", 0)

    n = settings.runs
    return Reliability(
        runs=n, all_on_time=perfect / n, container_on_time={c.id: on_time[c.id] / n for c in plan.containers},
        missed_departure={c.id: missed[c.id] / n for c in plan.containers},
        dock_busy_share=round(busy / staffed, 3) if staffed else 0)


def varied(settings: Settings) -> list[str]:
    late = f"{settings.late_chance:.0%}, by {settings.mean_late_minutes / 60:g} hours on average"
    out = [f"The cartons for a container are late with a chance of {late}",
           f"Loading takes longer or shorter, by about {settings.variability:.0%}"]
    return [*out, "Trucks, trains and ships arrive late, as often as the assumptions say"] if settings.transport_delays else out
