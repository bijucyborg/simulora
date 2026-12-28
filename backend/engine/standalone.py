"""Simulation without a plan: things turn up at random and wait for a free place. For questions about queues."""
from __future__ import annotations

import math
import random
import statistics

from pydantic import Field, model_validator

from sim.process import Arrivals, Breakdowns, Staff, arrive, run

from .base import Model
from .check import Check

DAYS = 200
PATIENCE = 600  # minutes after closing in which everybody is still served


class Point(Model):
    id: str
    name: str
    places: int = Field(ge=0, description="How many can be served here at the same time")
    stops_every_minutes: float = Field(default=0, ge=0, description="Average time between two breakdowns. 0: never")
    stops_for_minutes: float = Field(default=0, ge=0, description="Average length of a breakdown")


class Visit(Model):
    point_id: str
    minutes: float = Field(gt=0, le=1440)


class Kind(Model):
    id: str
    route: list[Visit] = Field(min_length=1)


class Rush(Model):
    kind_id: str
    start_minute: int = Field(ge=0)
    end_minute: int = Field(gt=0)
    per_hour: float = Field(gt=0, le=10_000)


class Shared(Model):
    """Equipment that several points need while they work, such as one card terminal."""
    name: str
    quantity: int = Field(gt=0)
    point_ids: list[str] = Field(min_length=1)


class Process(Model):
    opens: int = Field(ge=0)
    closes: int = Field(gt=0)
    target: float = Field(default=10, ge=0, description="A wait in minutes that people still find acceptable")
    points: list[Point] = Field(min_length=1)
    kinds: list[Kind] = Field(min_length=1)
    arrivals: list[Rush] = Field(min_length=1)
    shared: list[Shared] = Field(default_factory=list)
    variability: float = Field(default=0.5, ge=0, le=2, description="Spread of service times around the average")

    @model_validator(mode="after")
    def _fits(self):
        points, kinds = {x.id for x in self.points}, {x.id for x in self.kinds}
        if self.closes <= self.opens:
            raise ValueError("It must close later than it opens.")
        named = {v.point_id for k in self.kinds for v in k.route} | {i for x in self.shared for i in x.point_ids}
        if gone := named - points:
            raise ValueError(f"There is no point {', '.join(sorted(gone))}.")
        if gone := {a.kind_id for a in self.arrivals} - kinds:
            raise ValueError(f"Nothing says where {', '.join(sorted(gone))} goes.")
        return self


class Tested(Model):
    figures: dict[str, str]
    checks: list[Check]
    raw: dict = Field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return all(c.result != "failed" for c in self.checks)


def _day(q: Process, seed: int, factor: float) -> tuple[list[float], float]:
    routes = {k.id: tuple((v.point_id, v.minutes) for v in k.route) for k in q.kinds}
    jobs = arrive([Arrivals(a.kind_id, routes[a.kind_id], a.start_minute, a.end_minute, a.per_hour) for a in q.arrivals],
                  random.Random(f"arrivals/{seed}"), factor)
    never = q.closes + PATIENCE
    out = run(jobs, [Staff(p.id, q.opens, never) for p in q.points for _ in range(p.places)], rng=random.Random(f"work/{seed}"),
              variability=q.variability, shared=[(tuple(x.point_ids), x.quantity) for x in q.shared],
              breakdowns=[Breakdowns(p.id, p.stops_every_minutes, p.stops_for_minutes) for p in q.points
                          if p.stops_every_minutes and p.stops_for_minutes])
    return [out.waited.get(j.id, never - j.release) for j in jobs], max([*out.finished.values(), q.closes]) - q.closes


def waits(q: Process, factor: float = 1, days: int = DAYS) -> dict:
    every, daily, over = [], [], []
    for i in range(days):
        found, extra = _day(q, i, factor)
        every += found
        over.append(extra)
        if found:
            daily.append(statistics.fmean(found))
    if not every:
        return {"mean": 0.0, "error": 0.0, "p90": 0.0, "within": 1.0, "overrun": 0.0, "served": 0}
    every.sort()
    return {"mean": statistics.fmean(every), "error": 1.96 * statistics.pstdev(daily) / math.sqrt(len(daily)),
            "p90": every[int(len(every) * 0.9)], "within": sum(w <= q.target for w in every) / len(every),
            "overrun": statistics.fmean(over), "served": len(every) / days}


def test_process(q: Process) -> Tested:
    if any(not p.places for p in q.points):
        return Tested(figures={}, checks=[Check(name="A result exists", result="failed", text="A step has nobody working at it.")])
    real, busier, same = waits(q), waits(q, 1.3, 80), waits(q, days=80)
    helped = waits(q.model_copy(update={"points": [p.model_copy(update={"places": p.places + 1}) for p in q.points]}), days=80)
    sensible = busier["mean"] >= same["mean"] - 0.05 and helped["mean"] <= same["mean"] + 0.05
    routes = {k.id: k.route for k in q.kinds}
    load = {p.name: sum((a.end_minute - a.start_minute) / 60 * a.per_hour * sum(v.minutes for v in routes[a.kind_id] if v.point_id == p.id)
                        for a in q.arrivals) / (p.places * (q.closes - q.opens)) for p in q.points}
    steady = real["error"] <= max(0.5, 0.15 * real["mean"])
    checks = [
        Check(name="Behaves sensibly", result="passed" if sensible else "failed",
              text=f"With 30% more arrivals the average wait becomes {busier['mean']:.1f} minutes, with one more place at every step "
                   f"{helped['mean']:.1f}."),
        Check(name="Enough repetitions", result="passed" if steady else "unsure",
              text=f"Played through {DAYS} days, enough for a steady average." if steady
              else f"Played through {DAYS} days, but the average wait still varies by {real['error']:.1f} minutes."),
        Check(name="Matches the past", result="unsure", text="Not compared with past days, because no past data was given.")]
    shown = {"Average wait": f"{real['mean']:.1f} minutes, give or take {real['error']:.1f}",
             "9 out of 10 wait at most": f"{real['p90']:.0f} minutes",
             f"Waiting no longer than {q.target:g} minutes": f"{real['within']:.0%}",
             "Served per day, on average": f"{real['served']:.0f}",
             "Finished after closing time by, on average": f"{real['overrun']:.0f} minutes"}
    return Tested(figures=shown | {f"How busy {k} is": f"{v:.0%}" for k, v in load.items()}, checks=checks, raw=real)


test_process.__test__ = False  # not a test for pytest
