"""Runs against a real PostgreSQL. Set TEST_DB_PORT (and TEST_DB_PASSWORD) to enable."""
import os
import uuid

import asyncpg
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select, text

from app import jobs
from app.config import Settings
from app.db import make_engine, make_sessions
from app.main import create_app
from app.migrate import migrate
from app.models import DEFAULT_TENANT, Base, Run

pytestmark = pytest.mark.skipif(not os.environ.get("TEST_DB_PORT"), reason="no TEST_DB_PORT: needs PostgreSQL")


@pytest.fixture(scope="module")
def settings():
    """A database of its own, migrated from empty and dropped afterwards."""
    import asyncio

    base = Settings(db_port=int(os.environ.get("TEST_DB_PORT") or 0),
                    db_password=SecretStr(os.environ.get("TEST_DB_PASSWORD", "")))
    name = f"test_{uuid.uuid4().hex[:10]}"

    async def admin(sql):
        connection = await asyncpg.connect(**{**base.asyncpg_args(), "database": "postgres"})
        try:
            await connection.execute(sql)
        finally:
            await connection.close()

    asyncio.run(admin(f'CREATE DATABASE "{name}"'))
    s = base.model_copy(update={"db_name": name})
    with pytest.MonkeyPatch.context() as env:
        env.setenv("DB_PORT", str(s.db_port))
        env.setenv("DB_PASSWORD", s.db_password.get_secret_value())
        env.setenv("DB_NAME", name)
        migrate()
        migrate()  # running it again must be harmless
        yield s
    asyncio.run(admin(f'DROP DATABASE "{name}" WITH (FORCE)'))


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as c:
        yield c


async def query(settings, statement):
    engine = make_engine(settings)
    async with engine.connect() as connection:
        value = await connection.scalar(statement)
    await engine.dispose()
    return value


async def test_models_match_the_migration(settings):
    engine = make_engine(settings)

    def diff(connection):
        context = MigrationContext.configure(connection, opts={
            "include_name": lambda name, kind, _: kind != "table" or not name.startswith("pgqueuer")})
        return compare_metadata(context, Base.metadata)

    async with engine.connect() as connection:
        assert await connection.run_sync(diff) == []
    await engine.dispose()


def test_health(client):
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").json() == {"status": "ok"}


def test_ready_fails_without_a_database(settings):
    with TestClient(create_app(settings.model_copy(update={"db_name": "missing"}))) as c:
        assert c.get("/health/live").status_code == 200
        assert c.get("/health/ready").status_code == 503


def test_bad_requests(client):
    assert client.post("/api/runs", json={"pack": "nope"}).status_code == 404
    assert client.post("/api/runs", json={"pack": "load_planning", "scenario": {}}).status_code == 422
    assert client.get(f"/api/runs/{uuid.uuid4()}").status_code == 404
    assert [p["name"] for p in client.get("/api/packs").json()] == ["load_planning", "shift_planning"]


async def test_queued_and_stored_together_or_not_at_all(settings):
    engine = make_engine(settings)
    sessions = make_sessions(engine)
    queued = text("SELECT count(*) FROM pgqueuer")
    before = await query(settings, queued)
    run_id = uuid.uuid4()
    with pytest.raises(ZeroDivisionError):
        async with sessions.begin() as session:
            await jobs.submit(session, Run(id=run_id, tenant_id=DEFAULT_TENANT, pack="x", scenario={}))
            1 / 0  # noqa: B018
    assert await query(settings, queued) == before
    assert await query(settings, select(func.count()).select_from(Run).where(Run.id == run_id)) == 0
    await engine.dispose()


async def test_a_run_is_planned_and_stored(client, settings):
    created = client.post("/api/runs", json={"pack": "load_planning"})
    assert created.status_code == 202 and created.json()["status"] == "queued"
    run_id = created.json()["id"]
    engine = make_engine(settings)
    await jobs.run_plan(make_sessions(engine), uuid.UUID(run_id))
    await engine.dispose()
    done = client.get(f"/api/runs/{run_id}").json()
    assert done["status"] == "succeeded", done["error"]
    assert done["result"]["plan"]["freight_cost_cents"] == 445_000
    assert done["result"]["reliability"]["runs"] == 200


async def test_a_crash_gives_a_clean_message(client, settings, monkeypatch):
    def boom(*_):
        raise RuntimeError("password=hunter2")

    monkeypatch.setattr(jobs, "execute", boom)
    run_id = client.post("/api/runs", json={"pack": "load_planning"}).json()["id"]
    engine = make_engine(settings)
    await jobs.run_plan(make_sessions(engine), uuid.UUID(run_id))
    await engine.dispose()
    done = client.get(f"/api/runs/{run_id}").json()
    assert done["status"] == "failed" and done["error"] == jobs.FAILED
