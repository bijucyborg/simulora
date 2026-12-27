"""Reading any business system in the same way: what does it hold, what does a record look like, give me the rows.

Nothing in this package knows a particular system's records or fields. Reading only.
"""
from __future__ import annotations

import json
from typing import Protocol

from pydantic import BaseModel

MAX_ROWS = 50_000


class ConnectProblem(Exception):
    """Something the user can act on. The text is safe to show: it never contains the system's own error."""


class Collection(BaseModel):
    id: str
    label: str = ""


class Field(BaseModel):
    name: str
    label: str = ""
    type: str = ""
    links_to: str = ""


class Connection(Protocol):
    name: str

    async def collections(self) -> list[Collection]: ...
    async def count(self, collection: str) -> int | None: ...
    async def fields(self, collection: str) -> list[Field]: ...
    async def rows(self, collection: str, fields: list[str] | None = None, limit: int = MAX_ROWS) -> list[dict]:
        """Flat rows: a nested value is found under "outer.inner"; lists are kept as lists."""
        ...


def flat(row: dict, prefix: str = "") -> dict:
    out: dict = {}
    for k, v in row.items():
        if isinstance(v, dict):
            out |= flat(v, f"{prefix}{k}.")
        else:
            out[f"{prefix}{k}"] = v
    return out


def seen_fields(rows: list[dict]) -> list[Field]:
    """Fields as they occur in the data, for systems that do not describe them."""
    found: dict[str, str] = {}
    for row in rows:
        for k, v in row.items():
            kind = {bool: "yes/no", int: "number", float: "number", list: "list"}.get(type(v), "text")
            if k not in found or v not in (None, ""):
                found[k] = kind if v is not None else found.get(k, "")
    return [Field(name=k, type=t) for k, t in found.items()]


def short(value: object, size: int = 40) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= size else text[:size - 1] + "…"
