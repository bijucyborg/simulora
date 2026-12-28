"""Plays a plan through many times: what if people are absent and work takes longer or shorter?"""
from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field

from pydantic import Field

from sim.process import run

from .base import Model, Scene
from .problem import Plan, Problem


class Settings(Model):
    runs: int = Field(default=200, ge=1, le=5000)
    absence_rate: float = Field(default=0.05, ge=0, le=1, description="Chance a person misses a planned shift")
    variability: float = Field(default=0.2, ge=0, le=2, description="Spread of work times around the average")
    batch_size: int = Field(default=10, ge=1, description="Units that are passed on together")
    seed: int = 1
    follow_plan: bool = Field(default=False, description="Work is done in the order of the plan, not by due date alone")


class Load(Model):
    place_id: str
    busy_share: float
    average_waiting_batches: float


class Reliability(Model):
    runs: int
    all_well: float = Field(description="Share of runs in which everything in the plan worked out")
    each: dict[str, float] = Field(description="The same for each thing that was asked for")
    places: list[Load]
    bottleneck: str | None


@dataclass
class Tally:
    """Counts over several runs, and what went wrong in them."""
    runs: int = 0
    well: int = 0
    good: Counter = field(default_factory=Counter)
    busy: Counter = field(default_factory=Counter)
    staffed: Counter = field(default_factory=Counter)
    queue: Counter = field(default_factory=Counter)
    missed: Counter = field(default_factory=Counter)  # (place, day): how much absences there had to do with it

    @property
    def share(self) -> float:
        return self.well / self.runs if self.runs else 1.0


def scene_of(p: Problem, plan: Plan, x: Settings) -> Scene:
    scene = Scene(batch=x.batch_size, follow=x.follow_plan)
    for name, block, me in p.each():
        block.simulate(p, me, plan.parts[name], scene)
    return scene


def play(scene: Scene, x: Settings, first: int, last: int, tally: Tally | None = None) -> Tally:
    """Runs number `first` to `last`. The same number and seed always bring the same luck."""
    t = tally or Tally()
    for i in range(first, last):
        rng = random.Random(f"{x.seed}/{i}")
        here = [(who, day, not may_miss or rng.random() >= x.absence_rate) for who, day, may_miss in scene.staff]
        present = [who for who, _, there in here if there]
        out = run(scene.jobs, present, rng=rng, variability=x.variability, stock=scene.stock, arrivals=scene.deliveries)
        good = [k for k, works in scene.outcomes.items() if works(out, present)]
        t.runs += 1
        t.good.update(good)
        t.busy.update(out.busy)
        t.staffed.update(out.staffed)
        t.queue.update(out.mean_queue)
        if len(good) == len(scene.outcomes):
            t.well += 1
            continue
        first_due = min(scene.due[k] for k in scene.outcomes if k not in good)
        absent = [who.station for who, day, there in here if not there and day <= first_due]
        for place in absent:
            t.missed[place, first_due] += 1 / len(absent)
    return t


def simulate(p: Problem, plan: Plan, settings: Settings | None = None) -> Reliability:
    x = settings or Settings()
    scene = scene_of(p, plan, x)
    t = play(scene, x, 0, x.runs)
    loads = [Load(place_id=k, busy_share=round(t.busy[k] / n, 3), average_waiting_batches=round(t.queue[k] / x.runs, 1))
             for k, n in sorted(t.staffed.items()) if n and scene.jobs]
    return Reliability(runs=x.runs, all_well=t.share, each={k: t.good[k] / x.runs for k in scene.outcomes}, places=loads,
                       bottleneck=max(loads, key=lambda y: y.busy_share).place_id if loads else None)


def varied(x: Settings) -> list[str]:
    return [f"Each person misses a shift with a chance of {x.absence_rate:.0%}",
            f"Every piece of work takes longer or shorter, by about {x.variability:.0%}"]
