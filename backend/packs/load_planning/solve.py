"""Run the three stages in order. Each stage is optimised on its own, not all together."""
from __future__ import annotations

import time

from .containers import build_containers
from .pallets import build_pallets
from .schema import Plan, Scenario
from .validate import validate


def solve(s: Scenario, time_limit: float = 10) -> Plan:
    if problems := validate(s):
        raise ValueError("; ".join(problems))
    began = time.monotonic()
    pallets = build_pallets(s, seconds=time_limit / 2)
    containers, unshipped, cost = build_containers(s, pallets, seconds=time_limit)
    return Plan(status="partial" if unshipped else "complete", pallets=pallets, containers=containers,
                unshipped=unshipped, freight_cost_cents=cost, solve_seconds=round(time.monotonic() - began, 2))
