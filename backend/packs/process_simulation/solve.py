"""OR-Tools CP-SAT capacity analyzer & workstation investment optimizer for process simulation."""
from __future__ import annotations

from ortools.sat.python import cp_model

from packs.method import make_solver, run_solver

from .schema import Advice, Plan, PlannedStage, Scenario

SCALE = 10_000


def _effective_stage_loads(s: Scenario) -> tuple[dict[str, float], dict[str, float], float]:
    """Compute effective visits/day and effective minutes/unit per stage including branching and rework loops."""
    stages = {st.id: st for st in s.stages}
    total_share = sum(r.share_percent for r in s.routes)
    speed = 1.0 - s.time_reduction_percent / 100.0

    # Base visits per incoming order across routes + weighted mean service time
    base_visits: dict[str, float] = {sid: 0.0 for sid in stages}
    weighted_minutes: dict[str, float] = {sid: 0.0 for sid in stages}
    rework_prob = 0.0
    for r in s.routes:
        w = r.share_percent / total_share
        for sid in r.stages:
            st = stages[sid]
            eff_min = max(0.1, st.mean_minutes * r.time_multiplier * speed + s.extra_minutes_per_stage)
            base_visits[sid] += w
            weighted_minutes[sid] += w * eff_min
        # Probability an order on this route triggers at least one rework loop
        stay_ok = 1.0
        for sid in r.stages:
            if stages[sid].rework_percent > 0 and stages[sid].rework_to_stage_id:
                stay_ok *= 1.0 - stages[sid].rework_percent / 100.0
        rework_prob += w * (1.0 - stay_ok)

    # Geometric rework amplification (capped at 5 loops matching SimPy)
    amp = sum(rework_prob**k for k in range(6))
    visits_per_day = {sid: s.arrivals_per_day * base_visits[sid] * amp for sid in stages}
    eff_minutes = {
        sid: (weighted_minutes[sid] / base_visits[sid] if base_visits[sid] > 0 else stages[sid].mean_minutes * speed)
        for sid in stages
    }
    return visits_per_day, eff_minutes, amp


def solve(s: Scenario) -> Plan:
    """Use OR-Tools CP-SAT to evaluate capacity and optimally place any extra workstation budget."""
    visits_per_day, eff_minutes, amp = _effective_stage_loads(s)
    day_minutes = s.operating_hours_per_day * 60.0
    budget = s.extra_workstations_budget

    # Required workstation-minutes per day per stage (accounting for expected absenteeism)
    demand_ws_days: dict[str, float] = {}
    for st in s.stages:
        avail = max(0.2, 1.0 - st.absent_percent / 100.0)
        down = st.stops_for_minutes / (st.stops_every_minutes + st.stops_for_minutes) if st.stops_every_minutes > 0 else 0.0
        uptime = max(0.2, avail * (1.0 - down))
        demand_ws_days[st.id] = (visits_per_day[st.id] * eff_minutes[st.id]) / (day_minutes * uptime)

    model = cp_model.CpModel()
    added: dict[str, cp_model.IntVar] = {}
    util_vars: dict[str, cp_model.IntVar] = {}
    max_util = model.new_int_var(0, 100 * SCALE, "max_utilization")

    for st in s.stages:
        add_var = model.new_int_var(0, budget, f"add_{st.id}")
        added[st.id] = add_var
        req = round(demand_ws_days[st.id] * SCALE)
        u_var = model.new_int_var(0, 100 * SCALE, f"util_{st.id}")
        # Link exact utilization for every integer choice of added workstations 0..budget
        choices = [model.new_bool_var(f"pick_{st.id}_{k}") for k in range(budget + 1)]
        model.add_exactly_one(choices)
        model.add(add_var == sum(k * c for k, c in enumerate(choices)))
        for k, c in enumerate(choices):
            ws = st.workstations + k
            u_val = min(100 * SCALE, round(req / ws))
            model.add(u_var == u_val).only_enforce_if(c)
        model.add(max_util >= u_var)
        util_vars[st.id] = u_var

    model.add(sum(added.values()) <= budget)

    # Objective: minimize peak utilization first, then overload above target max, then total sum of utilizations, then added count
    target_hi = s.target_utilization_max * (SCALE // 100)
    overloads = []
    for st in s.stages:
        ov = model.new_int_var(0, 100 * SCALE, f"over_{st.id}")
        model.add(ov >= util_vars[st.id] - target_hi)
        overloads.append(ov)

    model.minimize(
        max_util * 10_000
        + sum(overloads) * 100
        + sum(util_vars.values())
        + sum(added.values())
    )

    solver = make_solver(10.0)
    status = run_solver(
        solver,
        model,
        f"Place {budget} extra workstation{'s' if budget != 1 else ''}" if budget else "Analyze stage capacities",
    )
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return Plan(
            status="no_solution",
            stages=[],
            added_workstations={},
            bottleneck_stage_id=s.stages[0].id,
            theoretical_capacity_per_day=0.0,
            rework_amplification=amp,
            advice=[Advice(rule="capacity", message="Could not compute a capacity plan for these settings.")],
        )

    planned: list[PlannedStage] = []
    added_map: dict[str, int] = {}
    for st in s.stages:
        add_n = int(solver.value(added[st.id]))
        if add_n > 0:
            added_map[st.id] = add_n
        tot = st.workstations + add_n
        util = demand_ws_days[st.id] / tot
        cap_day = (tot / demand_ws_days[st.id]) * s.arrivals_per_day if demand_ws_days[st.id] > 0 else float("inf")
        planned.append(PlannedStage(
            stage_id=st.id,
            base_workstations=st.workstations,
            added_workstations=add_n,
            total_workstations=tot,
            effective_minutes_per_unit=round(eff_minutes[st.id], 2),
            expected_visits_per_day=round(visits_per_day[st.id], 3),
            analytical_utilization=round(util, 4),
            capacity_per_day=round(cap_day, 2) if cap_day != float("inf") else 0.0,
        ))

    bottleneck = max(planned, key=lambda p: p.analytical_utilization)
    positive_caps = [p.capacity_per_day for p in planned if p.capacity_per_day > 0]
    theoretical_cap = min(positive_caps) if positive_caps else 0.0
    names = {st.id: st.name for st in s.stages}

    advice: list[Advice] = []
    if added_map:
        picks = ", ".join(
            f"+{n} at {names[sid]}" for sid, n in sorted(added_map.items(), key=lambda kv: -kv[1])
        )
        advice.append(Advice(
            rule="investment",
            message=f"Best placement for {sum(added_map.values())} new workstation(s): {picks}.",
        ))
    overloaded = [p for p in planned if p.analytical_utilization > s.target_utilization_max / 100.0]
    if overloaded:
        worst = max(overloaded, key=lambda p: p.analytical_utilization)
        need = max(1, int((demand_ws_days[worst.stage_id] / (s.target_utilization_max / 100.0)) + 0.9999) - worst.total_workstations)
        advice.append(Advice(
            rule="bottleneck",
            message=(
                f"{names[worst.stage_id]} is the bottleneck at {worst.analytical_utilization:.0%} expected load. "
                f"Adding {need} workstation(s) there would bring it within the {s.target_utilization_max}% target."
            ),
        ))
    underloaded = [p for p in planned if p.expected_visits_per_day > 0 and p.analytical_utilization < s.target_utilization_min / 100.0]
    if underloaded and not overloaded:
        spare = ", ".join(f"{names[p.stage_id]} ({p.analytical_utilization:.0%})" for p in underloaded[:3])
        advice.append(Advice(
            rule="balance",
            message=f"Spare capacity available at {spare}.",
        ))

    return Plan(
        status="optimal" if status == cp_model.OPTIMAL else "feasible",
        stages=planned,
        added_workstations=added_map,
        bottleneck_stage_id=bottleneck.stage_id,
        theoretical_capacity_per_day=round(theoretical_cap, 2),
        rework_amplification=round(amp, 4),
        advice=advice,
    )
