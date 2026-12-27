"""What the interface needs beside the chat: scenarios, their assumptions, plans, comparison and export."""
from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from agent.paths import Change

from . import jobs
from .export import workbook
from .models import DEFAULT_TENANT, Conversation, Run, SavedScenario
from .packs import PACKS
from .scenarios import ScenarioError, change, compare, create, new_run

router = APIRouter(prefix="/api")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class Demo(BaseModel):
    pack: str


class Changes(BaseModel):
    changes: list[Change] = Field(min_length=1, max_length=500)


async def _scenario(session, scenario_id: uuid.UUID) -> SavedScenario:
    found = await session.get(SavedScenario, scenario_id)
    if found is None or found.tenant_id != DEFAULT_TENANT:
        raise HTTPException(404, "There is no such scenario.")
    return found


async def _view(session, s: SavedScenario) -> dict:
    pack = PACKS[s.pack]
    runs = await session.scalars(select(Run).where(Run.scenario_id == s.id, Run.base_run_id.is_(None))
                                 .order_by(Run.created_at.desc()).limit(1))
    run = runs.first()
    return {"id": s.id, "name": s.name, "pack": s.pack, "parent_id": s.parent_id, "data": s.data,
            "assumptions": pack.assumptions(pack.scenario.model_validate(s.data)), "caution": pack.caution, "origin": s.origin,
            "run": {"id": run.id, "status": run.status, "error": run.error} if run else None}


@router.get("/conversations/{conversation_id}/scenarios")
async def list_scenarios(conversation_id: uuid.UUID, request: Request) -> list[dict]:
    """The scenarios with all their data and latest run, oldest first."""
    async with request.app.state.sessions() as session:
        rows = (await session.scalars(select(SavedScenario).where(
            SavedScenario.conversation_id == conversation_id, SavedScenario.tenant_id == DEFAULT_TENANT)
            .order_by(SavedScenario.created_at))).all()
        return [await _view(session, s) for s in rows]


@router.post("/demos", status_code=201)
async def start_demo(body: Demo, request: Request) -> dict:
    """A conversation with a demo that is already being planned. Needs no AI model."""
    async with request.app.state.sessions.begin() as session:
        c = Conversation(id=uuid.uuid4(), tenant_id=DEFAULT_TENANT, title="Demo")
        session.add(c)
        await session.flush()
        try:
            s = create(session, DEFAULT_TENANT, c.id, body.pack, None)
        except ScenarioError as error:
            raise HTTPException(404, str(error)) from None
        c.title = s.name[:200]
        await session.flush()
        await jobs.submit(session, new_run(s))
    return {"conversation_id": c.id, "scenario_id": s.id}


@router.post("/scenarios/{scenario_id}/changes")
async def change_and_plan(scenario_id: uuid.UUID, body: Changes, request: Request) -> dict:
    """Apply changes and plan the result. A scenario that was planned before stays, and a new version is made."""
    async with request.app.state.sessions.begin() as session:
        try:
            s, _ = await change(session, await _scenario(session, scenario_id), body.changes)
        except ScenarioError as error:
            raise HTTPException(422, str(error)) from None
        await session.flush()
        await jobs.submit(session, new_run(s))
    return {"scenario_id": s.id}


@router.post("/scenarios/{scenario_id}/runs", status_code=202)
async def plan(scenario_id: uuid.UUID, request: Request) -> dict:
    async with request.app.state.sessions.begin() as session:
        run = new_run(await _scenario(session, scenario_id))
        await jobs.submit(session, run)
    return {"run_id": run.id}


@router.get("/compare")
async def compare_two(first: uuid.UUID, second: uuid.UUID, request: Request) -> dict:
    async with request.app.state.sessions() as session:
        try:
            return await compare(session, await _scenario(session, first), await _scenario(session, second))
        except ScenarioError as error:
            raise HTTPException(409, str(error)) from None


@router.get("/runs/{run_id}/export.xlsx")
async def export(run_id: uuid.UUID, request: Request) -> Response:
    async with request.app.state.sessions() as session:
        run = await session.get(Run, run_id)
    if run is None or run.tenant_id != DEFAULT_TENANT or not run.result:
        raise HTTPException(404, "There is no finished plan to export.")
    name = re.sub(r"[^A-Za-z0-9]+", "-", run.scenario["name"]).strip("-")[:60] or "plan"
    return Response(workbook(run.pack, run.scenario, run.result), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'})
