"""Plans shifts with the building blocks `flow`, `stock`, `people` and `rules`. The solver code is in there."""
from __future__ import annotations

from engine.solve import solve as solve_blocks

from .convert import from_plan, to_problem
from .schema import Plan, Scenario
from .validate import validate


def solve(s: Scenario, time_limit: float = 30, workers: int = 1, advise: bool = True) -> Plan:
    if problems := validate(s):
        raise ValueError("; ".join(problems))
    return from_plan(solve_blocks(to_problem(s), time_limit, workers, advise))
