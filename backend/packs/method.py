"""A record of how a plan was made: what the solver was asked, what was checked and what was simulated.

It is written by the planners themselves while they work, never by an AI model.
"""
from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from importlib.metadata import version

from ortools.sat.python import cp_model
from pydantic import BaseModel

TOOLS = [
    {"name": "OR-Tools", "version": version("ortools"), "licence": "Apache 2.0", "maker": "Google",
     "url": "https://github.com/google/or-tools", "role": "finds the plan"},
    {"name": "SimPy", "version": version("simpy"), "licence": "MIT", "maker": "the SimPy team",
     "url": "https://gitlab.com/team-simpy/simpy", "role": "plays it through with disruptions"},
]


class Solve(BaseModel):
    """All solver calls with one goal. `gap` is how much better a plan could be at most, as a share of the goal."""
    goal: str
    calls: int = 1
    choices: int
    limits: int
    seconds: float
    result: str  # best, close, good or none
    gap: float | None


_log: ContextVar[list[Solve] | None] = ContextVar("solves", default=None)
RANK = ["best", "close", "good", "none"]


@contextmanager
def recording() -> Iterator[list[Solve]]:
    log: list[Solve] = []
    token = _log.set(log)
    try:
        yield log
    finally:
        _log.reset(token)


def run_solver(solver: cp_model.CpSolver, model: cp_model.CpModel, goal: str):
    """Solve, and note what was asked and what came out."""
    began = time.monotonic()
    status = solver.solve(model)
    log = _log.get()
    if log is None:
        return status
    gap = None
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        value = solver.objective_value
        gap = abs(value - solver.best_objective_bound) / max(1.0, abs(value))
        result = "best" if status == cp_model.OPTIMAL and gap < 1e-6 else "close" if status == cp_model.OPTIMAL else "good"
    else:
        result = "none"
    new = Solve(goal=goal, choices=len(model.proto.variables), limits=len(model.proto.constraints),
                seconds=time.monotonic() - began, result=result, gap=gap)
    old = next((s for s in log if s.goal == goal), None)
    if old is None:
        log.append(new)
    else:
        old.calls += 1
        old.choices += new.choices
        old.limits += new.limits
        old.seconds += new.seconds
        old.result = max(old.result, new.result, key=RANK.index)
        old.gap = max((g for g in (old.gap, new.gap) if g is not None), default=None)
    return status
