from __future__ import annotations

from packs.figures import Figure

from .problem import Plan, Problem
from .simulate import Reliability

STATUS = {"optimal": "Best possible plan", "feasible": "Good plan, not proven to be the cheapest",
          "no_solution": "No plan is possible"}


def figures(p: Problem, plan: Plan, reliability: Reliability | None) -> list[Figure]:
    out = [Figure(label="Result", value=STATUS[plan.status], unit="text")]
    for name, block, me in p.each() if plan.parts else ():
        out += block.figures(p, me, plan.parts[name])
    if plan.cost_cents > plan.least_cost_cents > 0:
        out.append(Figure(label="Extra cost so that the plan holds up", value=plan.cost_cents - plan.least_cost_cents, unit="money",
                          currency=p.currency))
    out += [Figure(label="What would help", value=a.message, unit="text") for a in plan.advice]
    if reliability:
        out.append(Figure(label="Chance that everything in the plan works out", value=reliability.all_well, unit="percent"))
        out += [Figure(label=f"Chance that {k} works out", value=v, unit="percent") for k, v in reliability.each.items()]
    return out
