"""Queueing and running plans."""
from __future__ import annotations

import asyncio
import logging
import uuid

from pgqueuer.db import AsyncpgDriver
from pgqueuer.queries import Queries
from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Run
from .packs import execute

log = logging.getLogger(__name__)
RUN_PLAN = "run_plan"
FAILED = "The planner failed unexpectedly. The details are in the worker log."


async def submit(session: AsyncSession, run: Run) -> None:
    """Store a run and queue it in one transaction: both happen or neither does."""
    session.add(run)
    await session.flush()
    raw = await (await session.connection()).get_raw_connection()
    await Queries(AsyncpgDriver(raw.driver_connection)).enqueue(RUN_PLAN, f"{run.workspace_id}/{run.id}".encode())


async def run_plan(sessions, run_id: uuid.UUID) -> None:
    async with sessions.begin() as session:
        run = await session.get(Run, run_id)
        if run is None or run.status in ("succeeded", "failed"):  # a repeated delivery
            return
        run.status = "running"
        base = await session.get(Run, run.base_run_id) if run.base_run_id else None
        args = (run.pack, run.scenario, run.simulation, base.result["plan"] if base else None)
    try:
        result = await asyncio.to_thread(execute, *args)
        values = {"status": "succeeded", "record": result.pop("record"), "result": result}
    except Exception:
        log.exception("Run %s failed", run_id)
        values = {"status": "failed", "error": FAILED}
    async with sessions.begin() as session:
        await session.execute(update(Run).where(Run.id == run_id).values(finished_at=func.now(), **values))
