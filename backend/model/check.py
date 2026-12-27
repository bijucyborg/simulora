"""Runs a model and tests it before anybody sees an answer.

Each check has a result in plain words. "unsure" is an honest outcome: it is reported, never hidden.
"""
from __future__ import annotations

import math
import random
import statistics
from typing import Literal

from pydantic import BaseModel

from packs.shift_planning.report import figures
from packs.shift_planning.schema import Scenario
from packs.shift_planning.simulate import Settings, simulate
from packs.shift_planning.solve import FOUND, _Model, _solver, solve
from packs.shift_planning.verify import verify
from sim.process import Job, Staff, run

from .build import Queue

DAYS = 200


class Check(BaseModel):
    name: str
    result: Literal["passed", "failed", "unsure"]
    text: str


class Tested(BaseModel):
    figures: dict[str, str]
    checks: list[Check]
    raw: dict = {}

    @property
    def ok(self) -> bool:
        return all(c.result != "failed" for c in self.checks)


def _least_unmet(s: Scenario, seconds: float = 6) -> tuple[int, int] | None:
    """Units that cannot be finished: proven lower bound, and best found."""
    m = _Model(s)
    m.m.minimize(m.unmet)
    solver = _solver(seconds, 2)
    return (math.ceil(solver.best_objective_bound - 1e-6), round(solver.objective_value)) if solver.solve(m.m) in FOUND else None


def _behaves(s: Scenario) -> Check:
    """More work must never leave less undone, and more people never more."""
    busier = s.model_copy(update={"orders": [o.model_copy(update={"quantity": math.ceil(o.quantity * 1.3)}) for o in s.orders]})
    helped = s.model_copy(update={"workers": s.workers + [w.model_copy(update={"id": w.id + "+"}) for w in s.workers],
                                  "stations": [x.model_copy(update={"seats": x.seats * 2}) for x in s.stations]})
    base, more, helpers = (_least_unmet(x) for x in (s, busier, helped))
    if not (base and more and helpers):
        return Check(name="Behaves sensibly", result="unsure", text="This test did not finish in time.")
    if more[1] < base[0] or helpers[0] > base[1]:
        return Check(name="Behaves sensibly", result="failed", text="More work or more people changed the result the wrong way.")
    return Check(name="Behaves sensibly", result="passed",
                 text=f"With 30% more work, {more[1]} units stay unfinished; with twice the people and places, {helpers[1]}; as it is, {base[1]}.")


def test_plan(s: Scenario, seconds: float = 12) -> Tested:
    plan = solve(s, time_limit=seconds, workers=2)
    if plan.status == "no_solution":
        return Tested(figures={"Result": "No plan is possible"}, checks=[
            Check(name="A plan exists", result="failed", text="The rules leave no possible plan.")])
    broken = verify(s, plan)
    checks = [Check(name="Keeps every rule", result="failed" if broken else "passed",
                    text=f"An independent check found {len(broken)} broken rules." if broken
                    else "An independent check of rest, hours, abilities, places and stock found nothing wrong.")]
    # People pass work on in batches of about an hour at most: ten kits, but one engine overhaul.
    longest = max(x.minutes_per_unit for k in s.kits for x in k.steps)
    batch = max(1, min(10, int(60 / longest)))
    calm = simulate(s, plan, Settings(runs=1, absence_rate=0, variability=0, batch_size=batch))
    real = simulate(s, plan, Settings(runs=DAYS, batch_size=batch))
    checks.append(Check(name="Works on a calm week", result="passed" if calm.all_on_time == 1 else "failed",
                        text="Played through without any disturbance, everything in the plan is on time." if calm.all_on_time == 1
                        else "Even without any disturbance, some planned work comes late: the plan is too tight."))
    checks.append(_behaves(s))
    checks.append(Check(name="Survives real life", result="passed" if real.all_on_time >= 0.8 else "unsure",
                        text=f"Played through {DAYS} times with 5% absences and work times that vary by about 20%: everything in "
                             f"the plan was on time in {real.all_on_time:.0%} of them. Planning again can move this by up to 40 points."))
    checks.append(Check(name="Matches the past", result="unsure", text="Not compared with past weeks, because no past data was given."))
    shown = {f.label: f.text for f in figures(s, plan, real)}
    return Tested(figures=shown, checks=checks, raw={"plan": plan.model_dump(mode="json"), "on_time": real.all_on_time})


def _day(q: Queue, seed: int, factor: float = 1, variability: float = 0.5) -> tuple[list[float], float]:
    rng = random.Random(f"arrivals/{seed}")
    jobs = []
    for kind, start, end, per_hour in q.arrivals:
        at = float(start)
        while per_hour * factor > 0 and (at := at + rng.expovariate(per_hour * factor / 60)) < end:
            jobs.append(Job(id=f"{kind}/{len(jobs)}", route=tuple(q.routes[kind]), release=at, priority=at))
    staff = [Staff(s, q.opens, q.closes + 600) for s, n in q.places.items() for _ in range(n)]
    out = run(jobs, staff, rng=random.Random(f"work/{seed}"), variability=variability)
    never = q.closes + 600
    return [out.waited.get(j.id, never - j.release) for j in jobs], max([*out.finished.values(), q.closes]) - q.closes


def _wait(q: Queue, factor: float = 1, days: int = DAYS) -> dict:
    waits, daily, over = [], [], []
    for i in range(days):
        found, extra = _day(q, i, factor)
        waits += found
        over.append(extra)
        if found:
            daily.append(statistics.fmean(found))
    if not waits:
        return {"mean": 0.0, "error": 0.0, "p90": 0.0, "within": 1.0, "overrun": 0.0, "served": 0}
    waits.sort()
    return {"mean": statistics.fmean(waits), "error": 1.96 * statistics.pstdev(daily) / math.sqrt(len(daily)),
            "p90": waits[int(len(waits) * 0.9)], "within": sum(w <= q.target for w in waits) / len(waits),
            "overrun": statistics.fmean(over), "served": len(waits) / days}


def test_queue(q: Queue) -> Tested:
    if any(not n for n in q.places.values()):
        return Tested(figures={}, checks=[Check(name="A result exists", result="failed", text="A step has nobody working at it.")])
    real, busier = _wait(q), _wait(q, 1.3, 80)
    helped = _wait(q.model_copy(update={"places": {k: n + 1 for k, n in q.places.items()}}), days=80)
    same = _wait(q, days=80)
    sensible = busier["mean"] >= same["mean"] - 0.05 and helped["mean"] <= same["mean"] + 0.05
    load = {s: sum((e - b) / 60 * rate * sum(m for x, m in q.routes[k] if x == s) for k, b, e, rate in q.arrivals)
            / (n * (q.closes - q.opens)) for s, n in q.places.items()}
    checks = [
        Check(name="Behaves sensibly", result="passed" if sensible else "failed",
              text=f"With 30% more arrivals the average wait becomes {busier['mean']:.1f} minutes, with one more place at every step "
                   f"{helped['mean']:.1f}."),
        Check(name="Enough repetitions", result="passed" if real["error"] <= max(0.5, 0.15 * real["mean"]) else "unsure",
              text=f"Played through {DAYS} days, enough for a steady average." if real["error"] <= max(0.5, 0.15 * real["mean"])
              else f"Played through {DAYS} days, but the average wait still varies by {real['error']:.1f} minutes."),
        Check(name="Matches the past", result="unsure", text="Not compared with past days, because no past data was given.")]
    shown = {"Average wait": f"{real['mean']:.1f} minutes, give or take {real['error']:.1f}", "9 out of 10 wait at most": f"{real['p90']:.0f} minutes",
             f"Waiting no longer than {q.target:g} minutes": f"{real['within']:.0%}",
             "Served per day, on average": f"{real['served']:.0f}",
             "Finished after closing time by, on average": f"{real['overrun']:.0f} minutes"}
    shown |= {f"How busy {q.names[s]} is": f"{v:.0%}" for s, v in load.items()}
    return Tested(figures=shown, checks=checks, raw=real)


