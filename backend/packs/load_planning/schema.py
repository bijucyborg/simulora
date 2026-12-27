"""Scenario and result models.

Lengths are millimetres, weights grams, money cents. Times are minutes from 00:00 on the first day.
x runs along the length, y across the width, z upwards.
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CartonType(Model):
    id: str
    name: str
    length_mm: int = Field(gt=0)
    width_mm: int = Field(gt=0)
    height_mm: int = Field(gt=0)
    weight_g: int = Field(gt=0)
    max_load_on_top_g: int = Field(ge=0, description="Most weight that may rest on one carton")
    can_rotate: bool = Field(default=True, description="May be turned 90 degrees flat; always stays upright")


class Order(Model):
    id: str
    carton_id: str
    quantity: int = Field(gt=0, le=20000)
    destination_id: str
    ready_minute: int = Field(default=0, ge=0, description="When the cartons are at the warehouse")
    due_minute: int = Field(gt=0, description="Latest arrival at the destination")


class PalletType(Model):
    length_mm: int = Field(default=1200, gt=0)
    width_mm: int = Field(default=800, gt=0)
    deck_height_mm: int = Field(default=144, gt=0)
    max_height_mm: int = Field(default=1200, gt=0, description="Including the deck")
    tare_g: int = Field(default=25_000, ge=0)
    max_load_g: int = Field(default=1_000_000, gt=0)
    max_stack_load_g: int = Field(default=800_000, ge=0, description="Weight a loaded pallet can carry on top")


class ContainerType(Model):
    id: str
    name: str
    length_mm: int = Field(gt=0)
    width_mm: int = Field(gt=0)
    height_mm: int = Field(gt=0)
    max_payload_g: int = Field(gt=0)


class Service(Model):
    id: str
    name: str
    mode: Literal["truck", "rail", "vessel"]
    destination_id: str
    departs_minute: int = Field(gt=0)
    arrives_minute: int = Field(gt=0)
    capacity_containers: int = Field(ge=0)
    cost_cents: dict[str, int] = Field(description="Price per container type id; only listed types are accepted")
    mean_delay_minutes: int = Field(default=0, ge=0, description="Average lateness on arrival")


class Docks(Model):
    count: int = Field(default=2, ge=1)
    open_minute: int = Field(default=360, ge=0, lt=1440)
    close_minute: int = Field(default=1320, gt=0, le=1440)
    minutes_per_pallet: int = Field(default=4, gt=0)
    minutes_per_container: int = Field(default=15, ge=0)
    cutoff_minutes: int = Field(default=60, ge=0, description="Loading must end this long before departure")


class Rules(Model):
    min_support: float = Field(default=0.7, gt=0, le=1, description="Share of a carton's base that must rest on something")
    stack_pallets: bool = True
    arrival_buffer_minutes: int = Field(
        default=0, ge=0, description="Plan to arrive this long before the due time, to absorb delays")
    balance_length_percent: float = Field(default=5, gt=0, le=50)
    balance_width_percent: float = Field(default=10, gt=0, le=50)


class Scenario(Model):
    name: str = "Load plan"
    start_date: date
    currency: str = Field(default="EUR", pattern="^[A-Z]{3}$", description="ISO code; amounts are in its cents")
    cartons: list[CartonType] = Field(min_length=1)
    orders: list[Order] = Field(min_length=1)
    pallet: PalletType = Field(default_factory=PalletType)
    containers: list[ContainerType] = Field(min_length=1)
    services: list[Service] = Field(min_length=1)
    docks: Docks = Field(default_factory=Docks)
    rules: Rules = Field(default_factory=Rules)


class Box(Model):
    order_id: str
    carton_id: str
    x: int
    y: int
    z: int = Field(description="Height above the pallet deck")
    length_mm: int
    width_mm: int
    height_mm: int


class Pallet(Model):
    id: str
    destination_id: str
    boxes: list[Box]
    height_mm: int = Field(description="Including the deck")
    weight_g: int = Field(description="Including the pallet itself")
    ready_minute: int
    due_minute: int


class Placement(Model):
    pallet_id: str
    x: int
    y: int
    z: int
    length_mm: int
    width_mm: int


class Container(Model):
    id: str
    type_id: str
    service_id: str
    placements: list[Placement] = Field(description="In loading order")


class Unshipped(Model):
    pallet_id: str
    reason: str


class Plan(Model):
    status: Literal["complete", "partial"]
    pallets: list[Pallet] = Field(default_factory=list)
    containers: list[Container] = Field(default_factory=list)
    unshipped: list[Unshipped] = Field(default_factory=list)
    freight_cost_cents: int = 0
    solve_seconds: float = 0
