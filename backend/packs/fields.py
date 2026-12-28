"""What a scenario assumes, as fields people can read and change. The interface turns units into everyday ones."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Kind = Literal["count", "money", "percent", "minutes", "length", "weight", "day", "days", "moment", "toggle", "text"]


class Entry(BaseModel):
    """`kind` gives the stored unit: money in cents, length in mm, weight in g, day as a day number, moment as
    minutes from the first midnight. `text` cannot be changed."""
    label: str
    path: str = ""
    kind: Kind
    value: Any
    min: float | None = None
    max: float | None = None
    assumed: bool = False  # filled in by the assistant, not given by anybody


class Row(BaseModel):
    label: str
    entries: list[Entry]


class Section(BaseModel):
    title: str
    help: str = ""
    rows: list[Row] = Field(default_factory=list)
