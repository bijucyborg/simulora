import asyncio
import os
import uuid
from contextlib import contextmanager

import asyncpg
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app import jobs
from app.access import COOKIE, hashed
from app.config import Settings
from app.db import APP_ROLE, make_sessions
from app.main import create_app
from app.migrate import migrate
from app.models import FIRST


@pytest.fixture(scope="module")
def settings():
    """A database of its own, migrated from empty and dropped afterwards."""
    base = Settings(db_user="simulora", db_port=int(os.environ.get("TEST_DB_PORT") or 0),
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
    owner = base.model_copy(update={"db_name": name})
    s = owner.model_copy(update={"db_user": APP_ROLE, "db_password": SecretStr("app-test")})  # as the service does
    object.__setattr__(s, "owner", owner)
    with pytest.MonkeyPatch.context() as env:
        env.setenv("DB_PORT", str(owner.db_port))
        env.setenv("APP_DB_PASSWORD", "app-test")
        env.setenv("DB_PASSWORD", owner.db_password.get_secret_value())
        env.setenv("DB_NAME", name)
        migrate()
        migrate()  # running it again must be harmless
        yield s
    asyncio.run(admin(f'DROP DATABASE "{name}" WITH (FORCE)'))


class Signed(TestClient):
    """Somebody who is signed in. An address that starts with ~ is in their workspace."""
    workspace = FIRST

    def request(self, method, url, **kw):
        return super().request(method, str(url).replace("~", f"/api/workspaces/{self.workspace}", 1), **kw)

    def become(self, token):
        self.cookies.clear()
        self.cookies.set(COOKIE, token)
        return self


def as_owner(settings, *statements):
    """Runs SQL past all rules, as the owner of the database."""
    async def run():
        connection = await asyncpg.connect(**settings.owner.asyncpg_args())
        try:
            return [await connection.fetch(sql, *args) for sql, *args in statements][-1]
        finally:
            await connection.close()
    return asyncio.run(run())


def person(settings, role="admin", workspace=FIRST, owner=False, name="Test Person"):
    """A new account that is signed in. Returns its id and cookie."""
    id_, token = uuid.uuid4(), uuid.uuid4().hex
    as_owner(settings,
             ("INSERT INTO users (id, tenant_id, email, name, owner) VALUES ($1, $2, $3, $4, $5)", id_, FIRST,
              f"{id_.hex}@example.org", name, owner),
             ("INSERT INTO sign_ins (token, user_id, expires_at) VALUES ($1, $2, now() + interval '1 hour')", hashed(token), id_),
             *([("INSERT INTO memberships (workspace_id, user_id, role) VALUES ($1, $2, $3)", workspace, id_, role)] if role else []))
    return id_, token


def new_workspace(settings, name="Other"):
    id_ = uuid.uuid4()
    as_owner(settings, ("INSERT INTO workspaces (id, tenant_id, name) VALUES ($1, $2, $3)", id_, FIRST, name))
    return id_


@pytest.fixture(scope="module")
def admin(settings):
    return person(settings)[1]


@pytest.fixture
def signed_app(settings, admin):
    """Starts the app for an admin, with a scripted AI model if one is given."""
    @contextmanager
    def start(model=None):
        with Signed(create_app(settings, model=model)) as c:
            yield c.become(admin)
    return start


@pytest.fixture
def client(signed_app):
    with signed_app() as c:
        yield c


@pytest.fixture
def worker(monkeypatch):
    """Runs a plan as soon as it is queued, instead of a separate process."""
    tasks = []

    async def submit(session, run):
        session.add(run)

        sessions = make_sessions(session.bind, run.workspace_id)
        run_id = run.id

        async def later():
            await asyncio.sleep(0.3)  # after the commit
            await jobs.run_plan(sessions, run_id)
        tasks.append(asyncio.create_task(later()))

    monkeypatch.setattr(jobs, "submit", submit)
