"""A whole problem and a whole plan, made of the parts of its blocks."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, SerializeAsAny, model_validator

from blocks import BLOCKS

from .base import Frame, Model


def _typed(parts: Any, kind: str) -> dict:
    if not isinstance(parts, dict) or (unknown := set(parts) - set(BLOCKS)):
        raise ValueError(f"Unknown building blocks: {', '.join(sorted(unknown)) if isinstance(parts, dict) else parts}. "
                         f"There are: {', '.join(BLOCKS)}.")
    return {k: getattr(BLOCKS[k], kind).model_validate(parts[k]) for k in BLOCKS if k in parts}


class Aims(Model):
    """How sturdy a plan has to be, and what that may cost."""
    on_time_percent: int = Field(default=80, ge=0, le=100, description="Share of simulated runs in which all must go well")
    extra_cost_percent: int = Field(default=10, ge=0, le=100, description="Most that may be added to the lowest cost for this")


class Problem(Model):
    name: str = "Plan"
    currency: str = Field(default="EUR", pattern="^[A-Z]{3}$")
    frame: Frame
    blocks: dict[str, SerializeAsAny[Model]] = Field(min_length=1)
    aims: Aims = Field(default_factory=Aims)
    words: dict[str, str] = Field(default_factory=dict, description="Everyday words, such as person: nurse")

    @model_validator(mode="before")
    @classmethod
    def _blocks(cls, data: Any) -> Any:
        return {**data, "blocks": _typed(data.get("blocks"), "schema")} if isinstance(data, dict) else data

    def word(self, name: str) -> str:
        return self.words.get(name, name)

    def each(self):
        """The blocks in use, with their part of the problem."""
        return [(k, BLOCKS[k], me) for k, me in self.blocks.items()]


class Advice(Model):
    rule: str
    message: str
    extra_units: int


class Choice(Model):
    """How the plan was chosen among several."""
    tried: int
    runs: int = Field(description="Simulated runs in total while choosing")
    first: float = Field(description="Chance of the cheapest plan")
    chosen: float
    aim: float
    calm: bool = Field(description="Does everything work out when nothing goes wrong?")


class Plan(Model):
    status: Literal["optimal", "feasible", "no_solution"]
    parts: dict[str, SerializeAsAny[Model]] = Field(default_factory=dict)
    missing: int = 0
    cost_cents: int = 0
    least_cost_cents: int = Field(default=0, description="Cost of the cheapest plan found, before making it sturdier")
    advice: list[Advice] = Field(default_factory=list)
    choice: Choice | None = None
    seconds: float = 0

    @model_validator(mode="before")
    @classmethod
    def _parts(cls, data: Any) -> Any:
        return {**data, "parts": _typed(data["parts"], "result")} if isinstance(data, dict) and data.get("parts") else data


def validate(p: Problem) -> list[str]:
    problems = [f"Shift '{x.name}' is all break and leaves no working time." for x in p.frame.shifts if x.work_minutes <= 0]
    if len({x.id for x in p.frame.shifts}) < len(p.frame.shifts):
        problems.append("Two shifts have the same id. Each needs its own.")
    return problems + [text for _, block, me in p.each() for text in block.validate(p, me)]
