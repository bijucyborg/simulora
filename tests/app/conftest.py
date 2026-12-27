import asyncio
import os
import uuid

import asyncpg
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app import jobs
from app.config import Settings
from app.db import make_sessions
from app.main import create_app
from app.migrate import migrate


@pytest.fixture(scope="module")
def settings():
    """A database of its own, migrated from empty and dropped afterwards."""
    base = Settings(db_port=int(os.environ.get("TEST_DB_PORT") or 0),
                    db_password=SecretStr(os.environ.get("TEST_DB_PASSWORD", "")),
                    secret_key=SecretStr(Fernet.generate_key().decode()), gemini_api_key=SecretStr(""),
                    anthropic_api_key=SecretStr(""), openai_api_key=SecretStr(""))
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


@pytest.fixture
def worker(monkeypatch):
    """Runs a plan as soon as it is queued, instead of a separate process."""
    tasks = []

    async def submit(session, run):
        session.add(run)

        sessions = make_sessions(session.bind)
        run_id = run.id

        async def later():
            await asyncio.sleep(0.3)  # after the commit
            await jobs.run_plan(sessions, run_id)
        tasks.append(asyncio.create_task(later()))

    monkeypatch.setattr(jobs, "submit", submit)
