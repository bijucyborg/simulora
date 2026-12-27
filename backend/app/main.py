"""HTTP API. There is no sign-in yet, so it must only be reachable from the same machine."""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from alembic.script import ScriptDirectory
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError
from sqlalchemy import text

from .chat import router
from .config import Settings
from .db import make_engine, make_sessions
from .jobs import submit
from .migrate import alembic_config
from .models import DEFAULT_TENANT, Run
from .packs import PACKS
from .systems import router as systems
from .workspace import router as workspace

WEB = Path(__file__).resolve().parent.parent / "web"  # the built interface, in the image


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


def create_app(settings: Settings | None = None, model=None) -> FastAPI:
    """`model` replaces the configured AI model in tests."""
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings, app.state.model = settings or Settings(), model
        engine = make_engine(app.state.settings)
        app.state.engine, app.state.sessions = engine, make_sessions(engine)
        yield
        await engine.dispose()

    app = FastAPI(title="or-simul", lifespan=lifespan)
    app.include_router(router)
    app.include_router(workspace)
    app.include_router(systems)
    head = ScriptDirectory.from_config(alembic_config()).get_current_head()

    @app.get("/health/live")
    async def live():
        return {"status": "ok"}

    @app.get("/health/ready")
    async def ready(request: Request):
        try:
            async with request.app.state.engine.connect() as connection:
                version = await connection.scalar(text("SELECT version_num FROM alembic_version"))
                queue = await connection.scalar(text("SELECT to_regclass('pgqueuer')"))
        except Exception:  # noqa: BLE001 - any failure means not ready
            raise HTTPException(503, "The database is not reachable or not set up.") from None
        if version != head or queue is None:
            raise HTTPException(503, "The database needs to be migrated.")
        return {"status": "ok"}

    @app.get("/api/packs")
    async def packs():
        return [{"name": name, "title": p.title, "about": p.about, "questions": p.questions} for name, p in PACKS.items()]

    @app.post("/api/runs", status_code=202)
    async def create_run(body: NewRun, request: Request) -> RunView:
        pack = PACKS.get(body.pack)
        if pack is None:
            raise HTTPException(404, f"There is no planner called '{body.pack}'.")
        try:
            scenario = pack.demo() if body.scenario is None else pack.scenario.model_validate(body.scenario)
        except ValidationError as error:
            raise HTTPException(422, [f"{'.'.join(map(str, e['loc']))}: {e['msg']}"
                                      for e in error.errors()]) from None
        if problems := pack.validate(scenario):
            raise HTTPException(422, problems)
        run = Run(tenant_id=DEFAULT_TENANT, pack=body.pack, scenario=scenario.model_dump(mode="json"))
        async with request.app.state.sessions.begin() as session:
            await submit(session, run)
            await session.refresh(run)
        return RunView.model_validate(run)

    @app.get("/api/runs/{run_id}")
    async def get_run(run_id: uuid.UUID, request: Request) -> RunView:
        async with request.app.state.sessions() as session:
            run = await session.get(Run, run_id)
        if run is None or run.tenant_id != DEFAULT_TENANT:
            raise HTTPException(404, "There is no such run.")
        return RunView.model_validate(run)

    if WEB.is_dir():
        app.mount("/", StaticFiles(directory=WEB, html=True))

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not request.url.path.startswith("/docs"):  # the API test page loads its scripts from elsewhere
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        return response

    return app
