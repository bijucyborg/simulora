"""Key figures and candid explanations for process simulation runs."""
from __future__ import annotations

from ..figures import Figure
from .schema import Plan, Scenario
from .simulate import Reliability

STATUS = {
    "optimal": "Best workstation placement found",
    "feasible": "Good workstation placement found",
    "no_solution": "Could not analyze this process",
}

COMPARISON_NOTE = (
    "Simulation figures come from fixed random seeds on this installation, so the same scenario always replays "
    "identically. Differences smaller than 2 percentage points in utilization or 3% in throughput are noise."
)

CAUTION = (
    "Fixed random seeds make every run repeatable. Differences smaller than 2 percentage points in utilization "
    "or 3% in throughput between versions are usually random variation."
)


def figures(s: Scenario, plan: Plan, reliability: Reliability | None) -> list[Figure]:
    names = {st.id: st.name for st in s.stages}
    out = [
        Figure(label="Result", value=STATUS[plan.status], unit="text"),
        Figure(label="Total workstations", value=sum(p.total_workstations for p in plan.stages)),
        Figure(label="Theoretical capacity per day", value=plan.theoretical_capacity_per_day),
    ]
    if plan.added_workstations:
        picks = ", ".join(f"+{n} {names.get(sid, sid)}" for sid, n in plan.added_workstations.items())
        out.append(Figure(label="Recommended additions", value=picks, unit="text"))
    if reliability:
        out += [
            Figure(label="Throughput per day", value=reliability.throughput_per_day),
            Figure(label="Average wait in queues", value=round(reliability.mean_wait_minutes / 60.0, 2), unit="hours"),
            Figure(label="Typical cycle time", value=round(reliability.p50_cycle_minutes / 60.0, 2), unit="hours"),
            Figure(label="Orders within target wait", value=reliability.within_target_wait, unit="percent"),
            Figure(label="Peak station utilization", value=reliability.peak_utilization, unit="percent"),
            Figure(label="Bottleneck stage", value=names.get(reliability.bottleneck_stage_id, reliability.bottleneck_stage_id), unit="text"),
            Figure(label="Rework rate", value=reliability.rework_rate, unit="percent"),
        ]
    out += [Figure(label="What would help", value=a.message, unit="text") for a in plan.advice]
    return out
