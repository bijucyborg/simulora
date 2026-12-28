from __future__ import annotations

from typing import Literal

from pydantic import Field

from engine.base import Model


class Rule(Model):
    """A fixed list of kinds, so that nobody has to write a formula."""
    id: str = Field(description="A short name, such as 'Ana and Ben apart'")
    kind: Literal["at_most", "at_least", "together", "apart", "never"] = Field(description=(
        "at_most / at_least: each of these people works at most / at least `count` such shifts in the whole plan. "
        "together: they always work the same shifts. apart: never two of them in the same shift. "
        "never: none of them works such a shift."))
    people: list[str] = Field(default_factory=list, description="Ids. Empty: everybody")
    place_ids: list[str] = Field(default_factory=list, description="Only these places. Empty: any")
    shift_ids: list[str] = Field(default_factory=list, description="Only these shifts. Empty: any")
    days: list[int] = Field(default_factory=list, description="Only these day numbers, 0 is the first. Empty: any")
    count: int = Field(default=0, ge=0, le=28, description="Only for at_most and at_least")


class Rules(Model):
    rules: list[Rule] = Field(default_factory=list)


class Nothing(Model):
    """This block decides nothing itself."""
