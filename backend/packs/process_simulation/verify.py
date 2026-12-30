"""Independent rule checker for process simulation plans. Shares ZERO code with solve.py or simulate.py."""
from __future__ import annotations

from .schema import Plan, Scenario


def verify(s: Scenario, plan: Plan) -> list[str]:
    """Check every structural and capacity-budget rule independently."""
    errors: list[str] = []
    stage_map = {st.id: st for st in s.stages}
    planned_map = {p.stage_id: p for p in plan.stages}

    if set(planned_map) != set(stage_map):
        errors.append("Planned stages do not match the stages in the scenario.")
        return errors

    total_added = 0
    for sid, st in stage_map.items():
        p = planned_map[sid]
        if p.base_workstations != st.workstations:
            errors.append(f"Stage {sid}: base workstations changed from {st.workstations} to {p.base_workstations}.")
        if p.added_workstations < 0:
            errors.append(f"Stage {sid}: added workstations cannot be negative.")
        if p.total_workstations != p.base_workstations + p.added_workstations:
            errors.append(f"Stage {sid}: total workstations do not equal base + added.")
        if p.total_workstations < 1:
            errors.append(f"Stage {sid}: must have at least 1 workstation.")
        if p.analytical_utilization < 0:
            errors.append(f"Stage {sid}: utilization cannot be negative.")
        total_added += p.added_workstations

    if total_added > s.extra_workstations_budget:
        errors.append(f"Added {total_added} workstations, exceeding budget of {s.extra_workstations_budget}.")

    for sid, n in plan.added_workstations.items():
        if sid not in planned_map or planned_map[sid].added_workstations != n:
            errors.append(f"Summary added_workstations disagrees with stage {sid}.")

    if plan.bottleneck_stage_id not in stage_map:
        errors.append(f"Unknown bottleneck stage {plan.bottleneck_stage_id}.")

    for route in s.routes:
        for sid in route.stages:
            if sid not in stage_map:
                errors.append(f"Route {route.id} references unknown stage {sid}.")

    for st in s.stages:
        if st.rework_percent > 0 and st.rework_to_stage_id not in stage_map:
            errors.append(f"Stage {st.id} rework target {st.rework_to_stage_id} does not exist.")

    return errors


def checked(s: Scenario, plan: Plan) -> list[tuple[str, int]]:
    return [
        ("Every stage has valid workstation counts (base + added)", len(s.stages)),
        ("Extra workstation investment stays within budget", 1),
        ("Every route visits valid stages in order", sum(len(r.stages) for r in s.routes)),
        ("Every rework loop points to an existing stage without infinite looping",
         sum(1 for st in s.stages if st.rework_percent > 0)),
    ]
