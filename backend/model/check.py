"""Plans or simulates a model and tests it before anybody sees an answer."""
from __future__ import annotations

from engine.check import test
from engine.problem import Problem
from engine.report import figures
from engine.simulate import Settings, simulate
from engine.solve import solve
from engine.standalone import Tested


def usual_batch(p: Problem) -> int:
    """People pass work on in batches of about an hour at most: ten small things, but one big job."""
    longest = max(x.minutes_per_unit for k in p.blocks["flow"].products for x in k.route)
    return max(1, min(10, int(60 / longest)))


def test_plan(p: Problem, seconds: float = 20) -> Tested:
    settings = Settings(batch_size=usual_batch(p), follow_plan=True)
    plan = solve(p, time_limit=seconds, workers=2, settings=settings)
    if plan.status == "no_solution":
        return Tested(figures={"Result": "No plan is possible"}, checks=test(p, plan, None, settings))
    real = simulate(p, plan, settings)
    return Tested(figures={f.label: f.text for f in figures(p, plan, real)}, checks=test(p, plan, real.all_well, settings),
                  raw={"plan": plan.model_dump(mode="json"), "on_time": real.all_well})
