from __future__ import annotations

from pydantic import Field

from engine.base import Model


class Step(Model):
    id: str
    name: str
    minutes_per_shift: int = Field(default=0, ge=0, description=(
        "Work time available in every shift without planned people, such as a machine. 0: only planned people work here"))


class Pass(Model):
    step_id: str
    minutes_per_unit: float = Field(gt=0, le=1440, description="Work minutes for one unit")


class Inside(Model):
    product_id: str
    quantity: int = Field(gt=0)


class Uses(Model):
    part_id: str
    quantity: int = Field(gt=0, description="Used for one unit, taken at its first step")


class Product(Model):
    """Whatever passes through the steps: goods, jobs, cases."""
    id: str
    name: str
    route: list[Pass] = Field(min_length=1, description="Steps in the order they are visited")
    contains: list[Inside] = Field(default_factory=list, description="Other products inside this one")
    uses: list[Uses] = Field(default_factory=list, description="Purchased parts")
    in_stock: int = Field(default=0, ge=0)


class Demand(Model):
    id: str
    product_id: str
    quantity: int = Field(gt=0)
    due_day: int = Field(ge=0, description="Must be finished by the end of this day; 0 is the first day")


class Flow(Model):
    steps: list[Step] = Field(min_length=1)
    products: list[Product] = Field(min_length=1)
    demand: list[Demand] = Field(min_length=1)
    spare_percent: int = Field(default=0, ge=0, le=100, description="Spare time planned on top of the expected work")


class Made(Model):
    product_id: str
    step_id: str
    day: int
    shift_id: str
    units: int


class Done(Model):
    demand_id: str
    asked: int
    done: int


class Work(Model):
    made: list[Made] = Field(default_factory=list)
    demand: list[Done] = Field(default_factory=list)

    @property
    def missing(self) -> int:
        return sum(x.asked - x.done for x in self.demand)
