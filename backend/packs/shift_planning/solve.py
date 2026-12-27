"""CP-SAT model for shift planning.

Work is planned per shift, in order of start time. A kit may pass through several
stations in one shift, but never reach a station in an earlier shift than the one
before it. A kit used inside another must be finished on an earlier day. Purchased parts
are taken when a kit is started and must have arrived by that day. Queues
within a shift are not modelled here; simulate.py tests them.

Solved in three stages: complete as many units as possible, find the cheapest and
fairest roster that still completes that many, then use what freedom is left (up to
1% of the cost) to have people in as early as possible. Without the last stage, equally
cheap plans differ widely in how well they survive delays.
"""
from __future__ import annotations

import math
import time
from collections import defaultdict
from fractions import Fraction
from itertools import pairwise

from ortools.sat.python import cp_model

from ..method import run_solver
from .schema import Advice, Assignment, OrderResult, Plan, Production, Scenario
from .validate import validate

EARLY_BUDGET = 0.01  # Extra cost allowed, as a share, for having people in earlier.
SECONDS = 60  # Durations are modelled in whole seconds.

RELAXATIONS = {
    "rest": "Allowing a shorter rest between shifts",
    "weekly_hours": "Allowing overtime beyond the weekly hours limit",
    "days_per_week": "Allowing more working days per week",
    "seats": "Adding places at the stations",
    "skills": "Training everyone for every station",
    "materials": "Having all parts in stock from the start",
}


class _Model:
    def __init__(self, s: Scenario, relax: str | None = None):
        self.s = s
        self.m = m = cp_model.CpModel()
        shifts = {x.id: x for x in s.shifts}
        stations = [x.id for x in s.stations]
        needed = {step.station_id for k in s.kits for step in k.steps}

        # x[w, d, shift, station]: this person works this shift at this station.
        self.x = x = {}
        for w in s.workers:
            for d in range(s.days):
                if d in w.unavailable_days:
                    continue
                for sh in shifts:
                    for st in stations:
                        if st in needed and (relax == "skills" or st in w.skills):
                            x[w.id, d, sh, st] = m.new_bool_var(f"x_{w.id}_{d}_{sh}_{st}")

        by_slot = defaultdict(list)     # (worker, day, shift)
        by_place = defaultdict(list)    # (day, shift, station)
        for (w, d, sh, st), var in x.items():
            by_slot[w, d, sh].append(var)
            by_place[d, sh, st].append(var)

        for w in s.workers:
            on = {(d, sh): sum(by_slot[w.id, d, sh]) for d in range(s.days) for sh in shifts
                  if by_slot[w.id, d, sh]}
            day_on = {d: sum(v for (dd, _), v in on.items() if dd == d) for d in range(s.days)}
            for d in range(s.days):
                m.add(day_on[d] <= 1)
            # Overlaps are always forbidden; the rest rule widens the required gap.
            gap = 0 if relax == "rest" else s.rules.min_rest_minutes
            slots = sorted(on, key=lambda k: k[0] * 1440 + shifts[k[1]].start_minute)
            for i, (d1, a) in enumerate(slots):
                end = d1 * 1440 + shifts[a].start_minute + shifts[a].duration_minutes
                for d2, b in slots[i + 1:]:
                    start = d2 * 1440 + shifts[b].start_minute
                    if d2 != d1 and start < end + gap:
                        m.add(on[d1, a] + on[d2, b] <= 1)
            for first in range(0, s.days, 7):
                week = range(first, min(first + 7, s.days))
                if relax != "weekly_hours":
                    m.add(sum(v * shifts[sh].work_minutes for (d, sh), v in on.items() if d in week)
                          <= w.max_weekly_minutes)
            if relax != "days_per_week":
                for first in range(max(1, s.days - 6)):
                    m.add(sum(day_on[d] for d in range(first, min(first + 7, s.days)))
                          <= s.rules.max_days_per_week)

        if relax != "seats":
            seats = {x.id: x.seats for x in s.stations}
            # Shifts that overlap in time share the same places.
            for st in needed:
                events = [(d, sh, d * 1440 + shifts[sh].start_minute) for d in range(s.days) for sh in shifts]
                for d, sh, t in events:
                    present = [v for d2, sh2, t2 in events if t2 <= t < t2 + shifts[sh2].duration_minutes
                               for v in by_place[d2, sh2, st]]
                    if len(present) > seats[st]:
                        m.add(sum(present) <= seats[st])

        # y[kit, station, slot]: units of this kit handled at this station in that shift.
        slots = sorted(((d, sh) for d in range(s.days) for sh in shifts),
                       key=lambda t: (t[0], shifts[t[1]].start_minute, shifts[t[1]].duration_minutes, t[1]))
        total = self._total_demand()
        self.y = y = {}
        for k in s.kits:
            for step in k.steps:
                for d, sh in slots:
                    y[k.id, step.station_id, d, sh] = m.new_int_var(
                        0, total[k.id], f"y_{k.id}_{step.station_id}_{d}_{sh}")

        def through(kit, station, day):
            return sum(y[kit, station, d, sh] for d, sh in slots if d <= day)

        slack = Fraction(100 + s.rules.slack_percent, 100)
        for st in needed:
            # Exact arithmetic: scale every rate at this station to whole numbers.
            rates = {k.id: Fraction(str(step.minutes_per_unit)) * SECONDS * slack
                     for k in s.kits for step in k.steps if step.station_id == st}
            scale = math.lcm(*(r.denominator for r in rates.values()))
            for d, sh in slots:
                capacity = sum(by_place[d, sh, st]) * shifts[sh].work_minutes * SECONDS * scale
                m.add(sum(int(r * scale) * y[k, st, d, sh] for k, r in rates.items()) <= capacity)

        for k in s.kits:
            for before, after in pairwise(k.steps):
                for i in range(len(slots)):
                    m.add(sum(y[k.id, after.station_id, d, sh] for d, sh in slots[:i + 1])
                          <= sum(y[k.id, before.station_id, d, sh] for d, sh in slots[:i + 1]))

        # Staffed shifts, weighted by how late they are. Weighting the work instead does not help: on the
        # day, people simply start whatever is waiting, so only who is there makes a difference.
        position = {slot: i for i, slot in enumerate(slots)}
        self.lateness = sum(position[d, sh] * v for (_, d, sh, _), v in x.items())
        self.done = {o.id: m.new_int_var(0, o.quantity, f"done_{o.id}") for o in s.orders}

        def shipped(kit, day):
            return sum(self.done[o.id] for o in s.orders if o.kit_id == kit and o.due_day <= day)

        for k in s.kits:
            last = k.steps[-1].station_id
            parents = [(p, c.quantity) for p in s.kits for c in p.components if c.kit_id == k.id]
            for d in range(s.days):
                used = sum(q * through(p.id, p.steps[0].station_id, d) for p, q in parents)
                m.add(k.initial_stock + through(k.id, last, d) >= shipped(k.id, d) + used)
                if parents:
                    m.add(k.initial_stock + through(k.id, last, d - 1) >= shipped(k.id, d - 1) + used)

        if relax != "materials":
            for part in s.materials:
                users = [(k, n.quantity) for k in s.kits for n in k.materials if n.material_id == part.id]
                for d in range(s.days if users else 0):
                    m.add(sum(q * through(k.id, k.steps[0].station_id, d) for k, q in users)
                          <= part.on_hand + sum(r.quantity for r in part.receipts if r.day <= d))

        self.unmet = sum(o.quantity - self.done[o.id] for o in s.orders)
        paid = {w.id: sum(v * shifts[sh].work_minutes for (ww, _, sh, _), v in x.items() if ww == w.id)
                for w in s.workers}
        # Cents times 60, so that hourly rates stay whole numbers.
        self.cost60 = sum(w.hourly_cost_cents * paid[w.id] for w in s.workers)
        longest = s.days * max(sh.work_minutes for sh in s.shifts)
        high, low = m.new_int_var(0, longest, "high"), m.new_int_var(0, longest, "low")
        for w in s.workers:
            m.add(paid[w.id] <= high)
            m.add(paid[w.id] >= low)
        self.spread60 = s.rules.fairness_cents_per_hour * (high - low)

    def _total_demand(self) -> dict[str, int]:
        """Most units of each kit that could ever be useful, counting use inside other kits."""
        kits = {k.id: k for k in self.s.kits}
        memo: dict[str, int] = {}

        def need(kit_id: str) -> int:
            if kit_id not in memo:
                memo[kit_id] = (sum(o.quantity for o in self.s.orders if o.kit_id == kit_id)
                                + sum(need(p.id) * c.quantity for p in kits.values()
                                      for c in p.components if c.kit_id == kit_id))
            return memo[kit_id]

        return {k: need(k) for k in kits}


def _solver(seconds: float, workers: int) -> cp_model.CpSolver:
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(seconds, 0.1)
    solver.parameters.num_workers = workers
    solver.parameters.random_seed = 1
    return solver


FOUND = (cp_model.OPTIMAL, cp_model.FEASIBLE)


def solve(s: Scenario, time_limit: float = 30, workers: int = 4, advise: bool = True) -> Plan:
    if problems := validate(s):
        raise ValueError("; ".join(problems))
    began = time.monotonic()

    model = _Model(s)
    model.m.minimize(model.unmet)
    first = _solver(time_limit * 0.3, workers)
    status1 = run_solver(first, model.m, "Finish as much as possible in time")
    if status1 not in FOUND:
        return Plan(status="no_solution", solve_seconds=time.monotonic() - began)

    everything = [*model.x.values(), *model.y.values(), *model.done.values()]

    def start_from(solver: cp_model.CpSolver) -> None:
        model.m.clear_hints()
        for var in everything:
            model.m.add_hint(var, solver.value(var))

    start_from(first)
    model.m.add(model.unmet <= round(first.objective_value))
    cost = model.cost60 + model.spread60
    model.m.minimize(cost)
    second = _solver(time_limit * 0.4, workers)
    second.parameters.relative_gap_limit = 0.005
    status2 = run_solver(second, model.m, "Then the lowest labour cost, shared fairly")
    best = second if status2 in FOUND else first

    start_from(best)
    model.m.add(cost <= math.floor(best.value(cost) * (1 + EARLY_BUDGET)))
    model.m.minimize(model.lateness)
    third = _solver(time_limit * 0.3, workers)
    third.parameters.relative_gap_limit = 0.01
    if run_solver(third, model.m, "Then people in as early as possible, for at most 1% more cost") in FOUND:
        best = third

    plan = _read(s, model, best, optimal=status1 == status2 == cp_model.OPTIMAL)
    if advise and plan.unmet_units:
        plan.advice = _advise(s, plan.unmet_units, workers)
    plan.solve_seconds = round(time.monotonic() - began, 2)
    return plan


def _read(s: Scenario, model: _Model, best: cp_model.CpSolver, optimal: bool) -> Plan:
    return Plan(
        status="optimal" if optimal else "feasible",
        assignments=[Assignment(worker_id=w, day=d, shift_id=sh, station_id=st)
                     for (w, d, sh, st), v in model.x.items() if best.value(v)],
        production=[Production(kit_id=k, station_id=st, day=d, shift_id=sh, units=best.value(v))
                    for (k, st, d, sh), v in model.y.items() if best.value(v)],
        orders=[OrderResult(order_id=o.id, ordered=o.quantity, completed=best.value(model.done[o.id]))
                for o in s.orders],
        labour_cost_cents=round(best.value(model.cost60) / 60),
        unmet_units=best.value(model.unmet),
    )


def _advise(s: Scenario, unmet: int, workers: int) -> list[Advice]:
    """Drop one rule at a time and report which would let more orders finish."""
    advice = []
    for rule, text in RELAXATIONS.items():
        if rule == "materials" and not s.materials:
            continue
        model = _Model(s, relax=rule)
        model.m.minimize(model.unmet)
        solver = _solver(3, workers)
        if run_solver(solver, model.m, "Which rule stands in the way of finishing more") in FOUND and (extra := unmet - round(solver.objective_value)) > 0:
            advice.append(Advice(rule=rule, extra_units=extra,
                                 message=f"{text} would complete at least {extra} more units."))
    return sorted(advice, key=lambda a: -a.extra_units)
