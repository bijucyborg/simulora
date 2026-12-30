"""Takes plans off the queue and runs them: `python -m app.worker`."""
from __future__ import annotations

import asyncio
import logging
import signal
import uuid
from pathlib import Path

import asyncpg
from pgqueuer import PgQueuer
from pgqueuer.db import AsyncpgDriver
from pgqueuer.models import Job

from .config import Settings
from .db import make_engine, make_sessions
from .jobs import RUN_PLAN, run_plan
from .models import FIRST

ALIVE = Path("/tmp/simulora-worker-alive")  # touched while the event loop is healthy


async def beat() -> None:
    while True:
        ALIVE.touch()
        await asyncio.sleep(10)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings()
    engine = make_engine(settings)
    connection = await asyncpg.connect(**settings.asyncpg_args())
    queue = PgQueuer(AsyncpgDriver(connection))

    @queue.entrypoint(RUN_PLAN, concurrency_limit=1)  # each solve already uses several cores
    async def handle(job: Job) -> None:
        workspace, _, run = job.payload.decode().rpartition("/")  # jobs queued before there were workspaces have no first part
        await run_plan(make_sessions(engine, uuid.UUID(workspace) if workspace else FIRST), uuid.UUID(run))

    loop = asyncio.get_running_loop()
    for name in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(name, queue.shutdown.set)
    heartbeat = asyncio.create_task(beat())
    try:
        await queue.run()
    finally:
        heartbeat.cancel()
        await connection.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
