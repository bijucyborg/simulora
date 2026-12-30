"""Invented multi-stage e-mobility assembly line example with parallel branches and a 3% QC rework loop."""
from __future__ import annotations

from datetime import date

from ..schema import Route, Scenario, Stage

QUESTIONS = [
    "We can add 3 new workstations. Where should we place them to relieve the bottleneck?",
    "What happens if a speed-up programme cuts stage times by 15%?",
    "What if we add 15 minutes of quality checks at every stage to cut rework from 3% down to 1%?",
    "What if incoming orders grow by 25% next quarter?",
]


def scenario() -> Scenario:
    return Scenario(
        name="Northport workshop assembly line",
        start_date=date(2027, 1, 4),
        operating_hours_per_day=8.0,
        arrivals_per_day=24.0,
        extra_workstations_budget=0,
        target_wait_minutes=45.0,
        target_utilization_min=75,
        target_utilization_max=90,
        stages=[
            Stage(id="frame", name="Frame assembly", workstations=4, mean_minutes=64, variability=0.30, absent_percent=5),
            Stage(id="drive_a", name="Drive unit A", workstations=3, mean_minutes=86, variability=0.35, absent_percent=8),
            Stage(id="drive_b", name="Drive unit B", workstations=2, mean_minutes=70, variability=0.30, absent_percent=4),
            Stage(id="chassis", name="Chassis & brakes", workstations=3, mean_minutes=48, variability=0.25, absent_percent=5),
            Stage(id="trim", name="Final trim", workstations=2, mean_minutes=30, variability=0.25),
            Stage(id="qc", name="Quality test & fix", workstations=1, mean_minutes=15, variability=0.30,
                  rework_percent=3.0, rework_to_stage_id="frame"),
        ],
        routes=[
            Route(id="standard", name="Standard model (Drive A)", share_percent=62,
                  stages=["frame", "drive_a", "chassis", "trim", "qc"]),
            Route(id="pro", name="Long-range model (Drive B)", share_percent=38,
                  stages=["frame", "drive_b", "chassis", "trim", "qc"]),
        ],
    )
