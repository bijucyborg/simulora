from __future__ import annotations

from pydantic import Field

from engine.base import Model


class Delivery(Model):
    day: int = Field(ge=0, description="Usable from the first shift of this day")
    quantity: int = Field(gt=0)


class Part(Model):
    id: str
    name: str
    on_hand: int = Field(ge=0, description="There when the plan starts")
    deliveries: list[Delivery] = Field(default_factory=list, description="Expected during the plan")


class Stock(Model):
    parts: list[Part] = Field(default_factory=list)


class Nothing(Model):
    """This block decides nothing itself."""
