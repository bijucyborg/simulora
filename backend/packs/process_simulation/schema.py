"""Typed input and output models for multi-stage process & queue simulation."""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Stage(Strict):
    """One workstation group or service point in the process."""
    id: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=100)
    workstations: int = Field(ge=1, le=500, description="Parallel workstations or servers available at this stage")
    mean_minutes: float = Field(gt=0, le=10_000, description="Average active work time per unit at this stage, in minutes")
    variability: float = Field(default=0.35, ge=0, le=2.0, description="Spread (CV) of service times around the average")
    absent_percent: int = Field(default=0, ge=0, le=80, description="Chance (%) a workstation is unstaffed on a given day")
    stops_every_minutes: float = Field(default=0, ge=0, description="Mean minutes between random breakdowns; 0 = never")
    stops_for_minutes: float = Field(default=0, ge=0, description="Mean minutes a breakdown lasts")
    rework_percent: float = Field(default=0, ge=0, le=50, description="Percent of units failing here and looping back for rework")
    rework_to_stage_id: str = Field(default="", max_length=60, description="Stage id where reworked units re-enter")


class Route(Strict):
    """One product family or job path through the workflow (enables parallel branches)."""
    id: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=100)
    share_percent: float = Field(gt=0, le=100, description="Share (%) of incoming orders following this route")
    stages: list[str] = Field(min_length=1, max_length=30, description="Ordered stage ids visited by this route")
    time_multiplier: float = Field(default=1.0, gt=0.1, le=5.0, description="Multiplier on stage times for this route")


class SharedTool(Strict):
    """Shared equipment required simultaneously by multiple stages."""
    id: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=100)
    quantity: int = Field(ge=1, le=200)
    stage_ids: list[str] = Field(min_length=1, max_length=30)


class Scenario(Strict):
    """Everything needed to simulate a multi-stage workflow and advise on capacity investments."""
    name: str = Field(min_length=1, max_length=200)
    start_date: date = Field(default=date(2027, 1, 4))
    operating_hours_per_day: float = Field(default=8.0, gt=0, le=24.0, description="Active production/service hours per day")
    arrivals_per_day: float = Field(gt=0, le=100_000, description="Average incoming orders, jobs, or visitors per operating day")
    extra_workstations_budget: int = Field(
        default=0, ge=0, le=50,
        description="Optional number of new workstations to invest; OR-Tools recommends the best stages to add them",
    )
    target_wait_minutes: float = Field(default=60.0, ge=0, le=10_000, description="Acceptable total wait in queues (minutes)")
    target_utilization_min: int = Field(default=75, ge=0, le=100, description="Target lower station utilization (%)")
    target_utilization_max: int = Field(default=90, ge=10, le=100, description="Target upper station utilization (%)")
    time_reduction_percent: int = Field(
        default=0, ge=-50, le=50,
        description="Percent reduction in stage times (e.g. 15 for a 15% speed-up initiative; negative means slower)",
    )
    extra_minutes_per_stage: float = Field(
        default=0.0, ge=0, le=480,
        description="Extra minutes added to every stage (e.g. 30 for embedded quality checks)",
    )
    stages: list[Stage] = Field(min_length=1, max_length=30)
    routes: list[Route] = Field(min_length=1, max_length=20)
    shared: list[SharedTool] = Field(default_factory=list, max_length=20)


class PlannedStage(Strict):
    stage_id: str
    base_workstations: int
    added_workstations: int
    total_workstations: int
    effective_minutes_per_unit: float
    expected_visits_per_day: float
    analytical_utilization: float
    capacity_per_day: float


class Advice(Strict):
    rule: str
    message: str


class Plan(Strict):
    status: Literal["optimal", "feasible", "no_solution"]
    stages: list[PlannedStage]
    added_workstations: dict[str, int] = Field(default_factory=dict)
    bottleneck_stage_id: str
    theoretical_capacity_per_day: float
    rework_amplification: float
    advice: list[Advice] = Field(default_factory=list)
