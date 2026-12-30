"""Runs against a real PostgreSQL. Set TEST_DB_PORT (and TEST_DB_PASSWORD) to enable."""
import os
import uuid

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app import jobs
from app.db import make_engine, make_sessions
from app.main import create_app
from app.models import FIRST, Base, Run

pytestmark = pytest.mark.skipif(not os.environ.get("TEST_DB_PORT"), reason="no TEST_DB_PORT: needs PostgreSQL")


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
    assert client.post("~/runs", json={"pack": "nope"}).status_code == 404
    assert client.post("~/runs", json={"pack": "load_planning", "scenario": {}}).status_code == 422
    assert client.get(f"~/runs/{uuid.uuid4()}").status_code == 404
    assert [p["name"] for p in client.get("/api/packs").json()] == ["load_planning", "process_simulation", "shift_planning"]


async def test_queued_and_stored_together_or_not_at_all(settings):
    engine = make_engine(settings)
    sessions = make_sessions(engine, FIRST)
    queued = text("SELECT count(*) FROM pgqueuer")
    before = await query(settings, queued)
    run_id = uuid.uuid4()
    with pytest.raises(ZeroDivisionError):
        async with sessions.begin() as session:
            await jobs.submit(session, Run(id=run_id, workspace_id=FIRST, pack="x", scenario={}))
            1 / 0  # noqa: B018
    assert await query(settings, queued) == before
    assert await query(settings, select(func.count()).select_from(Run).where(Run.id == run_id)) == 0
    await engine.dispose()


async def test_a_run_is_planned_and_stored(client, settings):
    created = client.post("~/runs", json={"pack": "load_planning"})
    assert created.status_code == 202 and created.json()["status"] == "queued"
    run_id = created.json()["id"]
    engine = make_engine(settings)
    await jobs.run_plan(make_sessions(engine, FIRST), uuid.UUID(run_id))
    await engine.dispose()
    done = client.get(f"~/runs/{run_id}").json()
    assert done["status"] == "succeeded", done["error"]
    assert done["result"]["plan"]["freight_cost_cents"] == 445_000
    assert done["result"]["reliability"]["runs"] == 200


async def test_a_crash_gives_a_clean_message(client, settings, monkeypatch):
    def boom(*_):
        raise RuntimeError("password=hunter2")

    monkeypatch.setattr(jobs, "execute", boom)
    run_id = client.post("~/runs", json={"pack": "load_planning"}).json()["id"]
    engine = make_engine(settings)
    await jobs.run_plan(make_sessions(engine, FIRST), uuid.UUID(run_id))
    await engine.dispose()
    done = client.get(f"~/runs/{run_id}").json()
    assert done["status"] == "failed" and done["error"] == jobs.FAILED
