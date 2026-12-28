"""Scenario and result models. Money is in cents, durations in minutes."""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from blocks.rules.schema import Rule


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Shift(Model):
    id: str
    name: str
    start_minute: int = Field(ge=0, lt=1440, description="Start, in minutes after midnight")
    duration_minutes: int = Field(gt=0, le=960, description="Length including breaks")
    break_minutes: int = Field(default=0, ge=0, description="Break time, neither paid nor productive")

    @property
    def work_minutes(self) -> int:
        return self.duration_minutes - self.break_minutes


class Station(Model):
    id: str
    name: str
    seats: int = Field(ge=0, description="Most people who can work here at the same time")


class Worker(Model):
    id: str
    name: str
    skills: list[str] = Field(description="Station ids this person can work at")
    hourly_cost_cents: int = Field(ge=0)
    max_weekly_minutes: int = Field(default=2400, ge=0)
    unavailable_days: list[int] = Field(default_factory=list, description="Day numbers, 0 is the first day")


class Step(Model):
    station_id: str
    minutes_per_unit: float = Field(gt=0, le=1440, description="Labour minutes for one kit")


class Component(Model):
    kit_id: str
    quantity: int = Field(gt=0)


class Receipt(Model):
    day: int = Field(ge=0, description="Usable from the first shift of this day")
    quantity: int = Field(gt=0)


class Material(Model):
    """A purchased part. Kits can only be started while there is enough of it."""
    id: str
    name: str
    on_hand: int = Field(ge=0, description="In the warehouse when the plan starts")
    receipts: list[Receipt] = Field(default_factory=list, description="Deliveries expected during the plan")


class MaterialNeed(Model):
    material_id: str
    quantity: int = Field(gt=0, description="Used for one kit, taken at its first station")


class Kit(Model):
    id: str
    name: str
    steps: list[Step] = Field(min_length=1, description="Stations in the order they are visited")
    components: list[Component] = Field(default_factory=list, description="Other kits packed inside this one")
    materials: list[MaterialNeed] = Field(default_factory=list, description="Purchased parts; empty: not limited")
    initial_stock: int = Field(default=0, ge=0)


class Order(Model):
    id: str
    kit_id: str
    quantity: int = Field(gt=0)
    due_day: int = Field(ge=0, description="Must be finished by the end of this day; 0 is the first day")


class Rules(Model):
    min_rest_minutes: int = Field(default=660, ge=0)
    max_days_per_week: int = Field(default=5, ge=0, le=7)
    slack_percent: int = Field(
        default=0, ge=0, le=100, description="Spare time planned on top of the expected work, for delays")
    fairness_cents_per_hour: int = Field(
        default=10, ge=0, description="Weight on the gap between the most and least worked person")
    on_time_percent: int = Field(default=80, ge=0, le=100, description=(
        "Aim: every order on time in at least this share of the simulated weeks. The planner adds people where it helps most"))
    extra_cost_percent: int = Field(
        default=10, ge=0, le=100, description="Most labour cost that may be added to the cheapest plan to reach that aim")


class Scenario(Model):
    name: str = "Shift plan"
    start_date: date
    currency: str = Field(default="EUR", pattern="^[A-Z]{3}$", description="ISO code; amounts are in its cents")
    days: int = Field(gt=0, le=28)
    shifts: list[Shift] = Field(min_length=1)
    stations: list[Station] = Field(min_length=1)
    workers: list[Worker] = Field(min_length=1)
    kits: list[Kit] = Field(min_length=1)
    materials: list[Material] = Field(default_factory=list, description="Stock of purchased parts, if it matters")
    orders: list[Order] = Field(min_length=1)
    rules: Rules = Field(default_factory=Rules)
    extra_rules: list[Rule] = Field(default_factory=list, description=(
        "Limits on who works when, such as two people who must not share a shift. Places are station ids"))


class Assignment(Model):
    worker_id: str
    day: int
    shift_id: str
    station_id: str


class Production(Model):
    kit_id: str
    station_id: str
    day: int
    shift_id: str
    units: int


class OrderResult(Model):
    order_id: str
    ordered: int
    completed: int


class Advice(Model):
    rule: str
    message: str
    extra_units: int


class Choice(Model):
    """How this plan was chosen among several."""
    tried: int
    runs: int
    first: float
    chosen: float
    aim: float
    calm: bool


class Plan(Model):
    status: Literal["optimal", "feasible", "no_solution"]
    assignments: list[Assignment] = Field(default_factory=list)
    production: list[Production] = Field(default_factory=list)
    orders: list[OrderResult] = Field(default_factory=list)
    labour_cost_cents: int = 0
    least_cost_cents: int = Field(default=0, description="Cost of the cheapest plan found, before making it sturdier")
    unmet_units: int = 0
    advice: list[Advice] = Field(default_factory=list)
    solve_seconds: float = 0
    choice: Choice | None = None
