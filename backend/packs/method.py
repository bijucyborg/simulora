"""A record of how a plan was made: what the solver was asked, what was checked and what was simulated.

It is written by the planners themselves while they work, never by an AI model.
"""
from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path

from ortools.sat.python import cp_model
from pydantic import BaseModel

TOOLS = [
    {"name": "OR-Tools", "version": version("ortools"), "licence": "Apache 2.0", "maker": "Google",
     "url": "https://github.com/google/or-tools", "role": "finds the plan"},
    {"name": "SimPy", "version": version("simpy"), "licence": "MIT", "maker": "the SimPy team",
     "url": "https://gitlab.com/team-simpy/simpy", "role": "plays it through with disruptions"},
]


WORK = 0.3  # solver work, in its own unit, that takes about a second on an ordinary computer
LOG_SIZE, LOGS = 30_000, 40
CODE = ("blocks", "engine", "packs", "sim")


class Call(BaseModel):
    """One solver call as it was: the settings OR-Tools was given, and what it printed."""
    parameters: str
    log: str


class Solve(BaseModel):
    """All solver calls with one goal. `gap` is how much better a plan could be at most, as a share of the goal."""
    goal: str
    calls: int = 1
    choices: int
    limits: int
    seconds: float
    result: str  # best, close, good or none
    gap: float | None
    repeatable: bool = True  # false if the emergency stop was needed, which depends on the clock
    raw: list[Call] = []


def make_solver(effort: float, workers: int = 1, gap: float = 0) -> cp_model.CpSolver:
    """Stops after a fixed amount of work and not after a time, so that the same input gives the same plan on a busy
    computer too. `effort` is roughly the number of seconds. The clock is only an emergency stop.
    One worker is enough: without taking turns it would only refine a single plan."""
    solver = cp_model.CpSolver()
    solver.parameters.interleave_search = True  # several strategies take turns and exchange what they find at fixed points
    solver.parameters.interleave_batch_size = 4
    solver.parameters.num_workers = workers
    solver.parameters.random_seed = 1
    solver.parameters.max_deterministic_time = max(effort, 0.1) * WORK
    solver.parameters.max_time_in_seconds = 300 + effort * 60
    solver.parameters.relative_gap_limit = gap
    return solver


TIMES = {"seconds", "solve_seconds"}


def _timeless(x: object) -> object:
    if isinstance(x, dict):
        return {k: _timeless(v) for k, v in x.items() if k not in TIMES}
    return [_timeless(v) for v in x] if isinstance(x, list) else x


def fingerprint(content: object) -> str:
    """Equal content, equal fingerprint. How long something took is not part of the content."""
    return hashlib.sha256(json.dumps(_timeless(content), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@lru_cache
def code_fingerprint() -> str:
    """Of the source code that plans, checks and simulates. After an update a plan may come out differently."""
    root, out = Path(__file__).parents[1], hashlib.sha256()
    for file in sorted(f for part in CODE for f in (root / part).rglob("*.py")):
        out.update(str(file.relative_to(root)).encode() + b"\0" + file.read_bytes())
    return out.hexdigest()


def _shortened(text: str) -> str:
    if len(text) <= LOG_SIZE:
        return text
    half = LOG_SIZE // 2
    return f"{text[:half]}\n[... {len(text) - LOG_SIZE} characters left out ...]\n{text[-half:]}"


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
    log = _log.get()
    lines: list[str] = []
    if log is not None:
        solver.parameters.log_search_progress, solver.parameters.log_to_stdout = True, False
        solver.log_callback = lines.append
    began = time.monotonic()
    status = solver.solve(model)
    if log is None:
        return status
    took = time.monotonic() - began
    gap = None
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        value = solver.objective_value
        gap = abs(value - solver.best_objective_bound) / max(1.0, abs(value))
        result = "best" if status == cp_model.OPTIMAL and gap < 1e-6 else "close" if status == cp_model.OPTIMAL else "good"
    else:
        result = "none"
    new = Solve(goal=goal, choices=len(model.proto.variables), limits=len(model.proto.constraints),
                seconds=took, result=result, gap=gap,
                repeatable=took < solver.parameters.max_time_in_seconds * 0.98)
    if sum(len(s.raw) for s in log) < LOGS:
        new.raw = [Call(parameters=str(solver.parameters).strip(), log=_shortened("\n".join(lines)))]
    old = next((s for s in log if s.goal == goal), None)
    if old is None:
        log.append(new)
    else:
        old.calls += 1
        old.choices += new.choices
        old.limits += new.limits
        old.seconds += new.seconds
        old.result = max(old.result, new.result, key=RANK.index)
        old.repeatable = old.repeatable and new.repeatable
        old.raw += new.raw
        old.gap = max((g for g in (old.gap, new.gap) if g is not None), default=None)
    return status
