"""Solves all blocks together with CP-SAT, then lets the simulation choose.

1. Deliver as much as possible of what was asked for.
2. Find the lowest cost that still delivers that much.
3. Make the plan sturdier: spend a little more, where the simulation shows that things go wrong, until the plan works out
   as often as the aim says or the allowed extra cost is used up.

The chance that a plan holds is a steep function of what it may cost, and the solver stops at a slightly different cost
for almost equal problems. With a fixed budget the chance would swing between them; with a fixed aim only the cost does, a little.

The same problem always gives the same plan: nothing here may depend on the clock (`time_limit` is an amount of work).
"""
from __future__ import annotations

import math
import time
from collections import Counter

from ortools.sat.python import cp_model

from packs.method import make_solver, run_solver

from .base import Build
from .problem import Advice, Choice, Plan, Problem, validate
from .simulate import Settings, Tally, play, scene_of

FOUND = (cp_model.OPTIMAL, cp_model.FEASIBLE)
LOOK, SURE = 60, 240  # simulated runs for a first impression, and before a plan is accepted
MOST, TRIES = 15, 60  # effort spent on sturdier plans in tenths of the limit, and attempts, as many end early
FREE = 0.01  # a plan may always cost this much more than the cheapest found, for having people in at the best times


def build(p: Problem, relax: str | None = None) -> tuple[Build, dict]:
    b = Build(p.frame, relax)
    readers = {name: block.contribute(b, me) for name, block, me in p.each()}
    b.settle()
    return b, readers


_solver = make_solver


def least_missing(p: Problem, seconds: float = 3, workers: int = 1) -> tuple[int, int] | None:
    """What cannot be delivered: the proven lower bound, and the best found."""
    b, _ = build(p)
    b.m.minimize(sum(b.missing))
    solver = _solver(seconds, workers)
    return (math.ceil(solver.best_objective_bound - 1e-6), round(solver.objective_value)) if solver.solve(b.m) in FOUND else None


def solve(p: Problem, time_limit: float = 30, workers: int = 1, advise: bool = True, settings: Settings | None = None) -> Plan:
    if problems := validate(p):
        raise ValueError("; ".join(problems))
    began = time.monotonic()
    b, readers = build(p)
    missing, cost = sum(b.missing), sum(b.cost60)

    b.m.minimize(missing)
    best = _solver(time_limit * 0.3, workers)
    status = run_solver(best, b.m, "Finish as much as possible in time")
    if status not in FOUND:
        return Plan(status="no_solution", seconds=time.monotonic() - began, advice=_advise(p, None, 0, workers) if advise else [])
    _start_from(b, best)
    bound = best.best_objective_bound
    if status != cp_model.OPTIMAL and best.value(missing) > bound + 0.5:
        # Saying that something cannot be finished is serious: search on before giving up.
        more = _solver(time_limit * 0.7, workers)
        more.parameters.random_seed = 2
        again = run_solver(more, b.m, "Finish as much as possible in time")
        if again in FOUND and more.value(missing) <= best.value(missing):
            bound = max(bound, more.best_objective_bound)
            best, status = more, again
            _start_from(b, best)
    unmet = best.value(missing)
    surely = unmet if status == cp_model.OPTIMAL else math.ceil(bound - 1e-6)  # proven to be out of reach
    b.m.add(missing <= unmet)
    proven, lowest = status == cp_model.OPTIMAL, best.value(cost)
    bound = 0.0
    if b.cost60:
        b.m.minimize(cost)
        second = _solver(time_limit * 0.2, workers, 0.005)
        status = run_solver(second, b.m, "Then the lowest labour cost")
        proven = proven and status == cp_model.OPTIMAL
        if status in FOUND:
            best, lowest, bound = second, second.value(cost), second.best_objective_bound
            _start_from(b, best)

    plan, choice, spent = _sturdy(p, b, readers, best, cost, lowest, bound, time_limit, workers, settings or Settings())
    if advise and plan.missing:  # may be less than the first step found
        plan.advice = _advise(p, plan.missing, min(surely, plan.missing), workers)
    return plan.model_copy(update={
        "status": "optimal" if proven and spent <= lowest * (1 + FREE) else "feasible", "choice": choice,
        "least_cost_cents": round(lowest / 60), "seconds": round(time.monotonic() - began, 2)})


def _start_from(b: Build, solver: cp_model.CpSolver) -> None:
    b.m.clear_hints()
    for v in b.vars:
        b.m.add_hint(v, solver.value(v))


def _read(readers: dict, solver: cp_model.CpSolver) -> Plan:
    parts = {name: read(solver.value) for name, read in readers.items()}
    return Plan(status="feasible", parts=parts, cost_cents=sum(getattr(x, "cost_cents", 0) for x in parts.values()),
                missing=sum(getattr(x, "missing", 0) for x in parts.values()))


def _sturdy(p: Problem, b: Build, readers: dict, best: cp_model.CpSolver, cost, lowest: float, bound: float, time_limit: float,
            workers: int, settings: Settings) -> tuple[Plan, Choice | None, float]:
    """Try plans that aim at being sturdy, play each one through, and keep the first that is good enough, or the best."""
    aim = p.aims.on_time_percent / 100
    limit = math.floor(lowest * (1 + p.aims.extra_cost_percent / 100))
    cap = min(limit, math.floor(lowest * (1 + FREE)))
    budget = b.m.add(cost <= cap) if b.cost60 else None
    luck = settings.model_copy(update={"seed": -1 - settings.seed})  # never the runs that are reported later
    b.add_goals()
    even = {i: g.weight for i, g in enumerate(b.goals)}
    weights, total = dict(even), sum(even.values())
    runs, tried, flat, searches, attempts, effort = 0, 0, 0, 0.0, 0, 3
    top: tuple | None = None
    first = None
    step = max(bound, lowest * 0.9) * 0.02
    while True:
        b.m.maximize(sum(round(10 * weights[i]) * g.var for i, g in enumerate(b.goals)) - sum(b.untidy))
        solver = _solver(time_limit * 0.1 * effort, workers, 0.002)
        solver.parameters.random_seed = tried + 1
        status = run_solver(solver, b.m, "Then the sturdiest plan for little extra cost")
        searches += effort * min(1, solver.response_proto.deterministic_time / solver.parameters.max_deterministic_time)
        attempts += 1
        found = solver if status in FOUND else best if top is None else None
        if found is not None:
            tried += 1
            plan = _read(readers, found)
            scene = scene_of(p, plan, settings)
            if not scene.outcomes:
                return plan, None, found.value(cost)
            calm = play(scene, luck.model_copy(update={"absence_rate": 0, "variability": 0}), 0, 1).share == 1
            tally = play(scene, luck, 0, LOOK // 2)
            if top is None or tally.share >= top[0][2] - 0.15:  # otherwise not worth a closer look
                play(scene, luck, LOOK // 2, LOOK, tally)
            if calm and tally.share >= aim - 0.08:
                play(scene, luck, LOOK, SURE, tally)
            runs += tally.runs
            first = tally.share if first is None else first
            enough = calm and tally.runs == SURE and tally.share >= min(aim + 0.01, 1)
            score = (enough, calm, tally.share - (0.03 if tally.runs < SURE else 0))
            if top is None or score > top[0]:
                better = top is None or score[2] > top[0][2] + 0.02
                top = (score, plan, tally, scene, found.value(cost))
                _start_from(b, found)
            else:
                better = False
            # Only counts once the money is spent: before that, the next attempt may cost more.
            flat = 0 if better else flat + (cap >= limit or not b.cost60)
            effort = 1 if better else min(4, effort + 1)  # a search that is stuck needs more work, not another try
        # Stop when it is good enough, when nothing more may be spent, or when enough was tried.
        if (top[0][0] or searches >= MOST or attempts >= TRIES or (cap >= limit and flat >= 3) or (not b.cost60 and flat >= 3)):
            break
        weights = _towards(top[2], top[3], b, even, total)
        if budget is not None:
            cap = min(limit, math.floor(cap + step * (1 if top[0][2] < aim - 0.1 else 0.5)))
            domain = budget.proto.linear.domain
            low = domain[0]
            domain.clear()
            domain.extend([low, cap])
    (_, calm, _), plan, tally, _, spent = top
    return plan, Choice(tried=tried, runs=runs, first=first, chosen=tally.share, aim=aim, calm=calm), spent


def _towards(tally: Tally, scene, b: Build, even: dict[int, float], total: float) -> dict[int, float]:
    """Move half of the weight to goals that help where the simulation went wrong."""
    failed = Counter({k: tally.runs - tally.good[k] for k in scene.outcomes})
    blame = {i: g.weight * (sum(failed[k] for k in g.helps) / max(1, len(g.helps)) + 2 * tally.missed.get(g.at, 0))
             for i, g in enumerate(b.goals)}
    share = sum(blame.values())
    return {i: 0.5 * w + (0.5 * total * blame[i] / share if share else 0.5 * w) for i, w in even.items()}


def _advise(p: Problem, unmet: int | None, surely: int, workers: int) -> list[Advice]:
    """Drop one rule at a time and report which would let more be finished, or make a plan possible at all.
    A rule is only blamed if the result is better than what is proven to be possible with it."""
    advice = []
    for _, block, me in p.each():
        for rule, text in block.relaxations(me).items():
            b, _ = build(p, relax=rule)
            b.m.minimize(sum(b.missing))
            solver = _solver(3, workers)
            if run_solver(solver, b.m, "Which rule stands in the way of finishing more") not in FOUND:
                continue
            if unmet is None:
                advice.append(Advice(rule=rule, extra_units=0, message=f"{text} would make a plan possible."))
            elif (left := round(solver.objective_value)) < surely:
                extra = unmet - left
                advice.append(Advice(rule=rule, extra_units=extra,
                                     message=f"{text} would complete at least {extra} more unit{'' if extra == 1 else 's'}."))
    advice.sort(key=lambda a: -a.extra_units)
    if unmet is not None and surely < unmet:
        advice.insert(0, Advice(rule="search.time", extra_units=0, message="Planning again: the search ran out of time, so it is not proven "
                                "that nothing more can be finished."))
    return advice
