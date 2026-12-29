from __future__ import annotations

from datetime import timedelta

from ..figures import Figure
from .schema import Plan, Scenario
from .shortages import shortages
from .simulate import Reliability

STATUS = {"optimal": "Best possible plan", "feasible": "Good plan, not proven to be the cheapest",
          "no_solution": "No plan is possible"}

# Measured on the demo by planning the same scenario repeatedly.
COMPARISON_NOTE = ("The same scenario always gives the same plan. But the planner stops at a good plan, so even a tiny change can "
                   "lead to another one that differs by about 10% in cost and 15 percentage points in on-time chances. Do not present smaller differences as an effect "
                   "of the change; say that the plans are too close to tell apart on that point.")

CAUTION = ("The same input always gives the same plan. Even a tiny change can lead to a different good plan, which moves on-time "
           "chances by up to about 15 points and costs by about 10%. Smaller differences between versions mean little.")


def figures(s: Scenario, plan: Plan, reliability: Reliability | None) -> list[Figure]:
    minutes = {x.id: x.work_minutes for x in s.shifts}
    stations = {x.id: x.name for x in s.stations}
    out = [
        Figure(label="Result", value=STATUS[plan.status], unit="text"),
        Figure(label="Labour cost", value=plan.labour_cost_cents, unit="money", currency=s.currency),
        *([Figure(label="Of that, to make the plan sturdier", value=plan.labour_cost_cents - plan.least_cost_cents, unit="money",
                  currency=s.currency)] if plan.labour_cost_cents > plan.least_cost_cents > 0 else []),
        Figure(label="People working", value=len({a.worker_id for a in plan.assignments})),
        Figure(label="Hours planned", value=sum(minutes[a.shift_id] for a in plan.assignments) / 60, unit="hours"),
        Figure(label="Kits ordered", value=sum(o.quantity for o in s.orders)),
        Figure(label="Kits not finished in time", value=plan.unmet_units),
    ]
    out += [Figure(label=f"Order {o.order_id} not finished in time", value=o.ordered - o.completed)
            for o in plan.orders if o.completed < o.ordered]
    missing = shortages(s) if plan.unmet_units else []
    if missing:
        for x in missing:
            day = s.start_date + timedelta(x.day)
            out.append(Figure(label="Missing parts", unit="text",
                              value=f"{x.missing:,} more {x.name} needed by {day:%A} {day.day} {day:%B}"))
    out += [Figure(label="What would help", value=a.message, unit="text") for a in plan.advice
            if not (missing and a.rule == "materials")]  # the exact shortage says more than this quick estimate
    if reliability:
        # The test only covers what the plan can finish. Say so when that is not everything.
        short = {o.order_id for o in plan.orders if o.completed < o.ordered}
        out.append(Figure(label="Chance that the kits in the plan are on time" if short
                          else "Chance that every order is on time", value=reliability.all_on_time, unit="percent"))
        out += [Figure(label=f"Chance that {'the planned part of ' if k in short else ''}order {k} is on time", value=v,
                       unit="percent") for k, v in reliability.order_on_time.items()]
        if reliability.bottleneck:
            out.append(Figure(label="Busiest station",
                              value=stations.get(reliability.bottleneck, reliability.bottleneck), unit="text"))
    return out
