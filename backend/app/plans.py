"""What the interface needs beside the chat: scenarios, their assumptions, plans, comparison and export."""
from __future__ import annotations

import asyncio
import re
import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from agent import provenance
from agent.paths import Change

from . import jobs
from .access import IN_WORKSPACE, Access, Planner, Viewer
from .export import workbook
from .models import Conversation, Run, SavedScenario
from .packs import PACKS, check_again
from .scenarios import ScenarioError, change, compare, create, new_run

router = APIRouter(prefix=IN_WORKSPACE)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class NewRun(BaseModel):
    pack: str
    scenario: dict | None = None  # leave out to plan the pack's demo


class RunView(BaseModel):
    id: uuid.UUID
    pack: str
    status: str
    result: dict | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None

    model_config = {"from_attributes": True}


class Demo(BaseModel):
    pack: str


class Changes(BaseModel):
    changes: list[Change] = Field(min_length=1, max_length=500)


async def _scenario(session, at: Access, scenario_id: uuid.UUID) -> SavedScenario:
    found = await at.find(session, SavedScenario, scenario_id)
    if found is None:
        raise HTTPException(404, "There is no such scenario.")
    return found


async def _view(session, s: SavedScenario) -> dict:
    pack = PACKS[s.pack]
    sections = pack.assumptions(pack.scenario.model_validate(s.data))
    filled = s.filled or {}
    for key, _, entry in provenance.entries(sections):
        entry.assumed = key in filled.get("assumed", [])
    runs = await session.scalars(select(Run).where(Run.scenario_id == s.id, Run.base_run_id.is_(None))
                                 .order_by(Run.created_at.desc()).limit(1))
    run = runs.first()
    return {"id": s.id, "name": s.name, "pack": s.pack, "parent_id": s.parent_id, "data": s.data,
            "assumptions": sections, "caution": pack.caution, "origin": s.origin, "people_from": filled.get("people_from"),
            "run": {"id": run.id, "status": run.status, "error": run.error} if run else None}


@router.get("/conversations/{conversation_id}/scenarios")
async def list_scenarios(conversation_id: uuid.UUID, at: Viewer) -> list[dict]:
    """The scenarios with all their data and latest run, oldest first."""
    async with at.sessions() as session:
        rows = (await session.scalars(select(SavedScenario).where(
            SavedScenario.conversation_id == conversation_id, SavedScenario.workspace_id == at.workspace_id)
            .order_by(SavedScenario.created_at))).all()
        return [await _view(session, s) for s in rows]


@router.post("/demos", status_code=201)
async def start_demo(body: Demo, at: Planner) -> dict:
    """A conversation with a demo that is already being planned. Needs no AI model."""
    async with at.sessions.begin() as session:
        c = Conversation(id=uuid.uuid4(), workspace_id=at.workspace_id, title="Demo")
        session.add(c)
        await session.flush()
        try:
            s = create(session, at.workspace_id, c.id, body.pack, None)
        except ScenarioError as error:
            raise HTTPException(404, str(error)) from None
        c.title = s.name[:200]
        await session.flush()
        await jobs.submit(session, new_run(s))
    return {"conversation_id": c.id, "scenario_id": s.id}


@router.post("/scenarios/{scenario_id}/changes")
async def change_and_plan(scenario_id: uuid.UUID, body: Changes, at: Planner) -> dict:
    """Apply changes and plan the result. A scenario that was planned before stays, and a new version is made."""
    async with at.sessions.begin() as session:
        try:
            s, _ = await change(session, await _scenario(session, at, scenario_id), body.changes)
        except ScenarioError as error:
            raise HTTPException(422, str(error)) from None
        await session.flush()
        await jobs.submit(session, new_run(s))
    return {"scenario_id": s.id}


@router.post("/scenarios/{scenario_id}/runs", status_code=202)
async def plan(scenario_id: uuid.UUID, at: Planner) -> dict:
    async with at.sessions.begin() as session:
        run = new_run(await _scenario(session, at, scenario_id))
        await jobs.submit(session, run)
    return {"run_id": run.id}


@router.get("/compare")
async def compare_two(first: uuid.UUID, second: uuid.UUID, at: Viewer) -> dict:
    async with at.sessions() as session:
        try:
            return await compare(session, await _scenario(session, at, first), await _scenario(session, at, second))
        except ScenarioError as error:
            raise HTTPException(409, str(error)) from None


@router.post("/runs", status_code=202)
async def create_run(body: NewRun, at: Planner) -> RunView:
    """Plan a scenario given in full, without a conversation."""
    pack = PACKS.get(body.pack)
    if pack is None:
        raise HTTPException(404, f"There is no planner called '{body.pack}'.")
    try:
        scenario = pack.demo() if body.scenario is None else pack.scenario.model_validate(body.scenario)
    except ValidationError as error:
        raise HTTPException(422, [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()]) from None
    if problems := pack.validate(scenario):
        raise HTTPException(422, problems)
    run = Run(id=uuid.uuid4(), workspace_id=at.workspace_id, pack=body.pack, scenario=scenario.model_dump(mode="json"))
    async with at.sessions.begin() as session:
        await jobs.submit(session, run)
        await session.refresh(run)
    return RunView.model_validate(run)


_checks = asyncio.Semaphore(1)  # a check keeps a processor busy for some seconds


@router.post("/runs/{run_id}/check")
async def check_run(run_id: uuid.UUID, at: Viewer) -> dict:
    """Check a finished plan again, here and now, against every rule and in the simulation. Changes nothing."""
    async with at.sessions() as session:
        run = await at.find(session, Run, run_id)
    if run is None or run.result is None:
        raise HTTPException(404, "There is no finished plan here.")
    async with _checks:
        return await asyncio.to_thread(check_again, run.pack, run.scenario, run.simulation, run.result)


@router.get("/runs/{run_id}")
async def get_run(run_id: uuid.UUID, at: Viewer) -> RunView:
    async with at.sessions() as session:
        run = await at.find(session, Run, run_id)
    if run is None:
        raise HTTPException(404, "There is no such run.")
    return RunView.model_validate(run)


@router.get("/runs/{run_id}/record")
async def run_record(run_id: uuid.UUID, at: Viewer) -> dict:
    """Everything the planner was given and gave back, as it was. Plans from before there were records have no solver logs."""
    async with at.sessions() as session:
        run = await at.find(session, Run, run_id)
        if run is None or run.result is None:
            raise HTTPException(404, "There is no finished plan here.")
        record = await session.scalar(select(Run.record).where(Run.id == run_id)) or {}
    method = run.result.get("method", {})
    return {"planner": run.pack, "input": run.scenario, "simulation_settings": record.get("simulation", run.simulation),
            "solver_calls": record.get("solves", []), "output": {k: run.result[k] for k in ("plan", "reliability")},
            "fingerprints": method.get("fingerprints"), "programs": method.get("tools", [])}


@router.post("/runs/{run_id}/repeat", status_code=202)
async def repeat(run_id: uuid.UUID, at: Planner) -> dict:
    """Make the same plan again from nothing but its input, to see whether it comes out the same. The plan itself stays."""
    async with at.sessions.begin() as session:
        old = await at.find(session, Run, run_id)
        if old is None or old.result is None or old.base_run_id:
            raise HTTPException(404, "There is no finished plan here.")
        run = Run(id=uuid.uuid4(), workspace_id=at.workspace_id, pack=old.pack, scenario=old.scenario, simulation=old.simulation)
        await jobs.submit(session, run)
    return {"run_id": run.id}


@router.get("/runs/{run_id}/export.xlsx")
async def export(run_id: uuid.UUID, at: Viewer) -> Response:
    async with at.sessions() as session:
        run = await at.find(session, Run, run_id)
    if run is None or not run.result:
        raise HTTPException(404, "There is no finished plan to export.")
    name = re.sub(r"[^A-Za-z0-9]+", "-", run.scenario["name"]).strip("-")[:60] or "plan"
    return Response(workbook(run.pack, run.scenario, run.result), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'})
