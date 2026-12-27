"""Reading and changing scenario data by path, for example `workers[ana].unavailable_days`.

List items are chosen by their id, by position, or all at once with `[*]`.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

TOKEN = re.compile(r"\.?([\w-]+)|\[([^\]]+)\]")


class PathError(ValueError):
    pass


class Change(BaseModel):
    op: Literal["set", "add_item", "remove", "increase", "multiply"] = Field(
        description="set: replace the value. add_item: append to a list. remove: delete this list item. "
                    "increase: add the number (may be negative). multiply: scale by the number, 1.2 is +20%.")
    path: str = Field(description="For example orders[ORD-101].quantity or workers[*].hourly_cost_cents")
    value: str = Field(default="", description="As JSON: 5, \"text\", [0,1] or {\"id\": ...}. Empty for remove.")


def tokens(path: str) -> list[str]:
    out, end = [], 0
    for match in TOKEN.finditer(path):
        if match.start() != end:
            break
        end = match.end()
        out.append(match[1] or f"[{match[2].strip()}]")
    if end != len(path):
        raise PathError(f"Cannot read the path '{path}'.")
    return out


def places(data: Any, path: str) -> list[tuple[Any, Any, str]]:
    """Every (container, key, exact path) the path refers to."""
    found: list[tuple[Any, Any, str]] = [({"": data}, "", "")]
    for token in tokens(path):
        following = []
        for container, key, at in found:
            here = container[key]
            if token.startswith("["):
                if not isinstance(here, list):
                    raise PathError(f"'{at}' is not a list.")
                name = token[1:-1].strip("'\"")
                ids = [str(x.get("id")) if isinstance(x, dict) else None for x in here]
                if name == "*":
                    chosen = range(len(here))
                elif name in ids:
                    chosen = [ids.index(name)]
                elif name.isdigit() and int(name) < len(here) and not any(ids):
                    chosen = [int(name)]
                else:
                    known = ", ".join(i for i in ids if i) or f"positions 0 to {len(here) - 1}"
                    raise PathError(f"There is no '{name}' in '{at}'. It has: {known[:600]}.")
                following += [(here, i, f"{at}[{ids[i] or i}]") for i in chosen]
            else:
                if not isinstance(here, dict) or token not in here:
                    known = f" It has: {', '.join(here)[:600]}." if isinstance(here, dict) else ""
                    raise PathError(f"There is no '{token}' in '{at or 'the scenario'}'.{known}")
                following.append((here, token, f"{at}.{token}".lstrip(".")))
        found = following
    return found


def apply(data: dict, changes: list[Change]) -> tuple[dict, list[str]]:
    """A changed copy, and a plain list of what changed."""
    import json

    data, done = copy.deepcopy(data), []
    for change in changes:
        targets = places(data, change.path)
        if not change.path or not targets:
            raise PathError("The path does not refer to anything that can be changed.")
        value = None
        if change.op != "remove":
            try:
                value = json.loads(change.value)
            except ValueError:
                raise PathError(f"The value for '{change.path}' is not valid JSON.") from None
        if change.op in ("increase", "multiply") and (isinstance(value, bool) or not isinstance(value, int | float)):
            raise PathError(f"'{change.op}' needs a number.")
        for container, key, at in reversed(targets):  # from the end, so that removing keeps positions valid
            old = copy.deepcopy(container[key])
            if change.op == "remove":
                if not isinstance(container, list):
                    raise PathError(f"'{at}' cannot be removed, only list items can.")
                del container[key]
                done.append(f"{at}: removed")
                continue
            if change.op == "set":
                container[key] = value
            elif change.op == "add_item":
                if not isinstance(old, list):
                    raise PathError(f"'{at}' is not a list.")
                container[key].append(value)
            else:
                if isinstance(old, bool) or not isinstance(old, int | float):
                    raise PathError(f"'{at}' is not a number.")
                new = old + value if change.op == "increase" else old * value
                container[key] = int(new + 0.5) if isinstance(old, int) and new >= 0 else new
            done.append(f"{at}: {json.dumps(shorten(old))} -> {json.dumps(shorten(container[key]))}")
    return data, done


def shorten(value: Any, items: int = 8, depth: int = 5) -> Any:
    """Long lists cut to a sample, so that the model never receives a whole dataset by accident."""
    if isinstance(value, list):
        if depth <= 0:
            return f"{len(value)} items"
        kept = [shorten(v, items, depth - 1) for v in value[:items]]
        return [*kept, f"... {len(value) - items} more, {len(value)} in total"] if len(value) > items else kept
    if isinstance(value, dict):
        return {k: shorten(v, items, depth - 1) for k, v in value.items()} if depth > 0 else "..."
    return value
