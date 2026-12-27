from __future__ import annotations

from collections import Counter

from ..figures import Figure
from .schema import Plan, Scenario
from .simulate import Reliability

COMPARISON_NOTE = ("On-time chances come from a limited number of simulated runs. Do not present differences below "
                   "10 percentage points as an effect of the change.")

CAUTION = "On-time chances come from 200 simulated runs. Differences below 10 points mean little."


def figures(s: Scenario, plan: Plan, reliability: Reliability | None) -> list[Figure]:
    services = {x.id: x for x in s.services}
    types = {t.id: t.name for t in s.containers}
    out = [
        Figure(label="Result", unit="text",
               value="Everything ships in time (a good plan, not proven to be the cheapest)"
               if plan.status == "complete" else "Some pallets cannot be shipped in time"),
        Figure(label="Freight cost", value=plan.freight_cost_cents, unit="money", currency=s.currency),
        Figure(label="Cartons", value=sum(len(p.boxes) for p in plan.pallets)),
        Figure(label="Pallets", value=len(plan.pallets)),
        Figure(label="Containers", value=len(plan.containers)),
        Figure(label="Pallets not shipped", value=len(plan.unshipped)),
    ]
    out += [Figure(label=f"Not shipped: {reason}", value=n)
            for reason, n in Counter(u.reason for u in plan.unshipped).items()]
    for c in plan.containers:
        out.append(Figure(label=f"Container {c.id}", unit="text",
                          value=f"{types[c.type_id]} on {services[c.service_id].name}, {len(c.placements)} pallets"))
    if reliability:
        out.append(Figure(label="Chance that every container is on time", value=reliability.all_on_time,
                          unit="percent"))
        out += [Figure(label=f"Chance that container {k} is on time", value=v, unit="percent")
                for k, v in reliability.container_on_time.items()]
    return out
