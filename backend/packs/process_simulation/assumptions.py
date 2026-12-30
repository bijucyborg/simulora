"""Editable human-unit assumptions for process simulation scenarios."""
from __future__ import annotations

from ..fields import Entry, Row, Section
from .schema import Scenario


def assumptions(s: Scenario) -> list[Section]:
    names = {st.id: st.name for st in s.stages}
    return [
        Section(
            title="Demand & operating hours",
            help="How busy the process is and how many hours it runs each day.",
            rows=[
                Row(label="Operating day", entries=[
                    Entry(label="Hours per day", path="operating_hours_per_day", kind="count",
                          value=s.operating_hours_per_day, min=1, max=24),
                    Entry(label="Incoming orders per day", path="arrivals_per_day", kind="count",
                          value=round(s.arrivals_per_day), min=1),
                ]),
                Row(label="Targets", entries=[
                    Entry(label="Acceptable wait", path="target_wait_minutes", kind="minutes",
                          value=s.target_wait_minutes, min=0),
                    Entry(label="Ideal load from", path="target_utilization_min", kind="percent",
                          value=s.target_utilization_min, min=0, max=100),
                    Entry(label="Up to", path="target_utilization_max", kind="percent",
                          value=s.target_utilization_max, min=10, max=100),
                ]),
            ],
        ),
        Section(
            title="Improvement proposals",
            help="Test capacity investments, process speed-ups, or extra quality checks in one click.",
            rows=[
                Row(label="Capacity investment", entries=[
                    Entry(label="New workstations to add (OR-Tools picks best stages)", path="extra_workstations_budget",
                          kind="count", value=s.extra_workstations_budget, min=0, max=50),
                ]),
                Row(label="Process speed & checks", entries=[
                    Entry(label="Stage time reduction", path="time_reduction_percent", kind="percent",
                          value=s.time_reduction_percent, min=-50, max=50),
                    Entry(label="Extra check time per stage", path="extra_minutes_per_stage", kind="minutes",
                          value=s.extra_minutes_per_stage, min=0, max=480),
                ]),
            ],
        ),
        Section(
            title="Stages & workstations",
            help="Change workstation counts, work times, absenteeism, or rework rates at any stage.",
            rows=[
                Row(label=st.name, entries=[
                    Entry(label="Workstations", path=f"stages[{st.id}].workstations", kind="count",
                          value=st.workstations, min=1, max=500),
                    Entry(label="Mean work time", path=f"stages[{st.id}].mean_minutes", kind="minutes",
                          value=st.mean_minutes, min=0.5),
                    Entry(label="Absenteeism", path=f"stages[{st.id}].absent_percent", kind="percent",
                          value=st.absent_percent, min=0, max=80),
                    Entry(label="Rework rate", path=f"stages[{st.id}].rework_percent", kind="percent",
                          value=st.rework_percent, min=0, max=50),
                    *([Entry(label="Rework returns to", kind="text", value=names.get(st.rework_to_stage_id, st.rework_to_stage_id))]
                      if st.rework_to_stage_id else []),
                ])
                for st in s.stages
            ],
        ),
        Section(
            title="Routes & product mix",
            rows=[
                Row(label=r.name, entries=[
                    Entry(label="Share of volume", path=f"routes[{r.id}].share_percent", kind="percent",
                          value=r.share_percent, min=1, max=100),
                    Entry(label="Path", kind="text", value=" → ".join(names.get(sid, sid) for sid in r.stages)),
                ])
                for r in s.routes
            ],
        ),
    ]
