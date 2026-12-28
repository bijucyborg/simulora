"""How the assistant's tools are offered to the AI model, and what they share during one turn."""
from __future__ import annotations

import inspect
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, get_type_hints
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from genkit import Genkit
from pydantic import BaseModel, ValidationError, create_model
from pydantic_core import to_jsonable_python

PROBLEM = "problem"  # marks the result of a tool that did not work; never a source for numbers
LIMITS = {"minItems", "maxItems", "minLength", "maxLength", "pattern", "additionalProperties", "title", "default"}


def _lighter(schema: object) -> object:
    """Some models refuse schemas with many limits. We check the limits ourselves when the tool is used."""
    if isinstance(schema, dict):
        return {k: {n: _lighter(x) for n, x in v.items()} if k in ("properties", "$defs") else _lighter(v)
                for k, v in schema.items() if k not in LIMITS or (k == "additionalProperties" and v)}
    return [_lighter(x) for x in schema] if isinstance(schema, list) else schema


@dataclass
class Deps:
    sessions: Callable
    workspace_id: uuid.UUID
    conversation_id: uuid.UUID
    user_texts: list[str] = field(default_factory=list)  # everything the user wrote, from our own records
    notify: Callable[[str], None] = lambda text: None
    access: Any = None  # the person chatting, for reading business systems with their rights
    time_zone: str = "UTC"
    steps: list[dict] = field(default_factory=list)  # what really happened, written by the tools and not by the model
    draft: dict = field(default_factory=dict)  # data matched so far: see matching.py
    reader: Any = None
    people: dict[str, str] = field(default_factory=dict)  # names hidden from the model
    calls: int = 0
    tokens: int = 0
    asked: set[str] = field(default_factory=set)  # what the user has been asked about
    assumed: list[str] = field(default_factory=list)  # in the latest plan of this turn, filled in by the assistant


class Problem(Exception):
    """Something the model should correct. Its text goes back to the model as the result of the tool."""


@dataclass
class Ctx:
    """One use of a tool."""
    deps: Deps
    did: str  # for people, in the past tense
    by: str  # which program did the work
    run_id: str | None = None


@dataclass(frozen=True)
class Tool:
    name: str
    about: str
    input: type[BaseModel]
    run: Callable
    did: str
    by: str
    light: bool = False


TOOLS: list[Tool] = []


def tool(did: str, by: str = "or-simul", light: bool = False):
    """Offer a function to the model. Its parameters after the first become the tool's input."""
    def register(fn):
        hints = get_type_hints(fn)
        parameters = list(inspect.signature(fn).parameters.values())[1:]
        fields = {q.name: (hints[q.name], ... if q.default is q.empty else q.default) for q in parameters}
        TOOLS.append(Tool(fn.__name__, inspect.getdoc(fn), create_model(fn.__name__, **fields), fn, did, by, light))
        return fn
    return register


def _offer(ai: Genkit, deps: Deps, t: Tool):
    async def run(input: object) -> object:
        ctx, began = Ctx(deps, t.did, t.by), time.monotonic()
        try:
            given = t.input.model_validate(input or {})
            out = to_jsonable_python(await t.run(ctx, **{k: getattr(given, k) for k in t.input.model_fields}))
        except ValidationError as error:
            out = {PROBLEM: "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())}
        except Problem as error:
            out = {PROBLEM: str(error)}
        failed = isinstance(out, dict) and PROBLEM in out
        deps.steps.append({"did": ctx.did, "by": ctx.by, "seconds": round(time.monotonic() - began, 1), "run_id": ctx.run_id,
                           "corrected": failed})
        return out
    return ai.tool(t.name, description=t.about, input_schema=_lighter(t.input.model_json_schema()) if t.light else t.input.model_json_schema())(run)


def _uuid(text: str) -> uuid.UUID:
    try:
        return uuid.UUID(text)
    except ValueError:
        raise Problem("That is not a valid id. Use an id returned by another tool.") from None


def _today(deps: Deps) -> date:
    try:
        return datetime.now(ZoneInfo(deps.time_zone)).date()
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return datetime.now(UTC).date()
