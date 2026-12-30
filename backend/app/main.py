"""HTTP API. Who may use what is declared with each endpoint: see access.py."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from alembic.script import ScriptDirectory
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from . import auth, chat, connections, plans, sso, systems, tokens, workspaces
from .access import IN_WORKSPACE, SignedIn, Viewer, public
from .auth import offer_setup
from .config import Settings
from .db import make_engine, make_sessions
from .migrate import alembic_config
from .packs import PACKS

log = logging.getLogger(__name__)
WEB = Path(__file__).resolve().parent.parent / "web"  # the built interface, in the image


def _from_elsewhere(request: Request) -> bool:
    """Browsers say which site a request comes from. Programs do not, but they also have no cookie to misuse."""
    origin = request.headers.get("origin")
    if origin is None:
        return request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none")
    return urlsplit(origin).netloc not in (request.headers.get("host"), urlsplit(request.app.state.settings.public_url).netloc)


def create_app(settings: Settings | None = None, model=None) -> FastAPI:
    """`model` replaces the configured AI model in tests."""
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings, app.state.model = settings or Settings(), model
        engine = make_engine(app.state.settings)
        app.state.engine, app.state.sessions = engine, make_sessions(engine)
        try:
            await offer_setup(app.state.sessions)
        except Exception as error:  # noqa: BLE001 - not reachable or not migrated: /health/ready says so
            log.warning("The database is not ready: %s", type(error).__name__)
        yield
        await engine.dispose()

    app = FastAPI(title="Simulora", lifespan=lifespan)
    for part in (auth, sso, workspaces, tokens, chat, plans, systems, connections):
        app.include_router(part.router)
    head = ScriptDirectory.from_config(alembic_config()).get_current_head()

    @app.get("/health/live", dependencies=[public])
    async def live():
        return {"status": "ok"}

    @app.get("/health/ready", dependencies=[public])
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

    def _pack_list():
        return [{"name": name, "title": p.title, "about": p.about, "questions": p.questions} for name, p in PACKS.items()]

    @app.get("/api/packs")
    async def packs(user: SignedIn):
        return _pack_list()

    @app.get(f"{IN_WORKSPACE}/packs")
    async def workspace_packs(at: Viewer):
        return _pack_list()

    if WEB.is_dir():
        app.mount("/", StaticFiles(directory=WEB, html=True))

    @app.middleware("http")
    async def headers(request: Request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS") and _from_elsewhere(request):
            return JSONResponse({"detail": "This request came from another website and was refused."}, 403)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not request.url.path.startswith("/docs"):  # the API test page loads its scripts from elsewhere
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        return response

    return app
