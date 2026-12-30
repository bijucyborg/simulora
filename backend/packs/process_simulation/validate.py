"""Input validation for process simulation scenarios."""
from __future__ import annotations

from .schema import Scenario


def validate(s: Scenario) -> list[str]:
    problems: list[str] = []
    stage_ids = [st.id for st in s.stages]
    if len(stage_ids) != len(set(stage_ids)):
        problems.append("Two stages share the same id.")
    known = set(stage_ids)
    route_ids = [r.id for r in s.routes]
    if len(route_ids) != len(set(route_ids)):
        problems.append("Two routes share the same id.")
    if s.target_utilization_min > s.target_utilization_max:
        problems.append("Target minimum utilization cannot exceed maximum utilization.")
    total_share = sum(r.share_percent for r in s.routes)
    if total_share <= 0:
        problems.append("Route shares must add up to more than 0%.")
    for r in s.routes:
        missing = [sid for sid in r.stages if sid not in known]
        if missing:
            problems.append(f"Route '{r.name}' references unknown stage(s): {', '.join(missing)}.")
    for st in s.stages:
        if st.rework_percent > 0:
            if not st.rework_to_stage_id:
                problems.append(f"Stage '{st.name}' has {st.rework_percent:g}% rework but no rework target stage.")
            elif st.rework_to_stage_id not in known:
                problems.append(f"Stage '{st.name}' sends rework to unknown stage '{st.rework_to_stage_id}'.")
        if st.stops_every_minutes > 0 and st.stops_for_minutes <= 0:
            problems.append(f"Stage '{st.name}' has a breakdown interval without a breakdown length.")
    for tool in s.shared:
        missing = [sid for sid in tool.stage_ids if sid not in known]
        if missing:
            problems.append(f"Shared tool '{tool.name}' references unknown stage(s): {', '.join(missing)}.")
    return problems
