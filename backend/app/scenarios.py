"""Changing, planning and comparing scenarios: used by the assistant and by the interface alike."""
from __future__ import annotations

import uuid

from pydantic import ValidationError
from sqlalchemy import select

from agent import provenance
from agent.paths import Change, PathError, apply
from packs.figures import Figure, show

from .models import Run, SavedScenario
from .packs import PACKS


class ScenarioError(ValueError):
    """Something the user can put right. Safe to show."""


def checked(pack: str, data: dict) -> dict:
    try:
        scenario = PACKS[pack].scenario.model_validate(data)
    except ValidationError as error:
        problems = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()[:10]]
        raise ScenarioError("The scenario is not valid. " + "; ".join(problems)) from None
    if problems := PACKS[pack].validate(scenario):
        raise ScenarioError("The scenario has problems. " + " ".join(problems[:10]))
    return scenario.model_dump(mode="json")


def create(session, workspace_id: uuid.UUID, conversation_id: uuid.UUID, pack: str, data: dict | None,
           texts: list[str] | None = None) -> SavedScenario:
    """Without data: the planner's demo. `texts` is what the user wrote, when the assistant filled in the data."""
    if pack not in PACKS:
        raise ScenarioError(f"Choose one of: {', '.join(PACKS)}.")
    filled = data is not None and texts is not None
    data = checked(pack, PACKS[pack].demo().model_dump(mode="json") if data is None else data)
    new = SavedScenario(id=uuid.uuid4(), workspace_id=workspace_id, conversation_id=conversation_id, pack=pack,
                        name=data["name"][:200], data=data)
    if filled:
        p = PACKS[pack]
        new.filled = {"assumed": provenance.assumed(p.assumptions, p.scenario.model_validate(data), texts)}
    session.add(new)
    return new


async def change(session, old: SavedScenario, changes: list[Change], new_name: str = "",
                 texts: list[str] | None = None) -> tuple[SavedScenario, list]:
    """Changes in place, or in a copy when a name is given or the scenario has been planned. `texts` is what the user wrote,
    when the assistant makes the change."""
    try:
        # Filled up first, because older scenarios lack assumptions that were added since.
        before = PACKS[old.pack].scenario.model_validate(old.data)
        data, done = apply(before.model_dump(mode="json"), changes)
    except PathError as error:
        raise ScenarioError(str(error)) from None
    planned = await session.scalar(select(Run.id).where(Run.scenario_id == old.id).limit(1))
    name = new_name.strip()
    if not name:
        name = old.name
        if planned:
            taken = set(await session.scalars(select(SavedScenario.name).where(
                SavedScenario.conversation_id == old.conversation_id)))
            base = old.name.rsplit(" (version ", 1)[0]
            name = next(n for i in range(2, len(taken) + 3) if (n := f"{base[:180]} (version {i})") not in taken)
    data = checked(old.pack, {**data, "name": name[:200]})
    p = PACKS[old.pack]
    marked = provenance.after_change(p.assumptions, before, p.scenario.model_validate(data), (old.filled or {}).get("assumed", []),
                                     changes, texts)
    filled = {**(old.filled or {}), "assumed": marked} if marked or old.filled else None
    if not (new_name.strip() or planned):
        old.data, old.name, old.filled = data, name[:200], filled
        return old, done
    new = SavedScenario(id=uuid.uuid4(), workspace_id=old.workspace_id, conversation_id=old.conversation_id,
                        parent_id=old.id, pack=old.pack, name=name[:200], data=data, origin=old.origin,
                        filled=filled)
    session.add(new)
    return new, done


def assumed_in(s: SavedScenario) -> list[str]:
    p = PACKS[s.pack]
    return provenance.summary(p.assumptions, p.scenario.model_validate(s.data), (s.filled or {}).get("assumed", []))


def new_run(s: SavedScenario, **kw) -> Run:
    return Run(id=uuid.uuid4(), workspace_id=s.workspace_id, pack=s.pack, scenario=s.data, scenario_id=s.id, **kw)


async def latest_run(session, scenario_id: uuid.UUID) -> Run | None:
    """The newest finished plan, leaving out repeated stress tests."""
    return await session.scalar(select(Run).where(Run.scenario_id == scenario_id, Run.status == "succeeded",
                                                  Run.base_run_id.is_(None)).order_by(Run.created_at.desc()).limit(1))


async def compare(session, a: SavedScenario, b: SavedScenario) -> dict:
    if a.pack != b.pack:
        raise ScenarioError("These two scenarios use different planners and cannot be compared.")
    sides = []
    for s in (a, b):
        run = await latest_run(session, s.id)
        if run is None:
            raise ScenarioError(f"'{s.name}' has no plan yet.")
        sides.append({f.label: f for f in map(Figure.model_validate, run.result["figures"])})
    left, right = sides
    rows = []
    for label in dict.fromkeys([*left, *right]):
        x, y = left.get(label), right.get(label)
        row = {"figure": label, "first": x.text if x else "-", "second": y.text if y else "-"}
        if x and y and not isinstance(x.value, str) and not isinstance(y.value, str):
            digits = 2 if x.unit == "percent" else 6  # so that the difference matches the rounded figures shown
            delta = round(y.value, digits) - round(x.value, digits)
            row["difference"] = show(delta, x.unit, x.currency, sign=True)
            if x.unit in ("money", "hours", "count") and x.value:
                row["difference_percent"] = f"{delta / x.value * 100:+.1f}%"
        rows.append(row)
    proven = all(side["Result"].value == "Best possible plan" for side in sides)
    return {"first": a.name, "second": b.name, "figures": rows,
            "note": None if proven else PACKS[a.pack].comparison_note,
            "caution": None if proven else PACKS[a.pack].caution}
