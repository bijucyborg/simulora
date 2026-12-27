"""Bring the database up to date: `python -m app.migrate`. Run once before starting the service."""
from __future__ import annotations

import asyncio
from pathlib import Path

import asyncpg
from alembic import command
from alembic.config import Config
from pgqueuer.db import AsyncpgDriver
from pgqueuer.queries import Queries

from .config import Settings
from .db import APP_ROLE

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"


def alembic_config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    return config


async def migrate_queue(settings: Settings) -> None:
    connection = await asyncpg.connect(**settings.asyncpg_args())
    try:
        queries = Queries(AsyncpgDriver(connection))
        if await queries.schema_is_installed():
            await queries.upgrade()
        else:
            await queries.install()
    finally:
        await connection.close()


async def allow_service(settings: Settings) -> None:
    """Create the restricted role the service uses, or bring it up to date."""
    password = settings.app_db_password.get_secret_value()
    if not password:
        raise SystemExit("Set APP_DB_PASSWORD in .env. See .env.example.")
    connection = await asyncpg.connect(**settings.asyncpg_args())
    try:
        for _ in range(20):
            try:
                exists = await connection.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", APP_ROLE)
                await connection.execute(await connection.fetchval(
                    "SELECT format($1, $2::text)", f"{'ALTER' if exists else 'CREATE'} ROLE {APP_ROLE} LOGIN NOSUPERUSER "
                    "NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD %L", password))
                break
            except (asyncpg.UniqueViolationError, asyncpg.DuplicateObjectError, asyncpg.InternalServerError):
                await asyncio.sleep(0.2)  # another installation on the same database server does the same right now
        else:
            raise SystemExit("The database role could not be created.")
        await connection.execute(f"""
            GRANT USAGE ON SCHEMA public TO {APP_ROLE};
            GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE};
            GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE};
            REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM {APP_ROLE};""")
    finally:
        await connection.close()


async def _after(settings: Settings) -> None:
    await migrate_queue(settings)
    await allow_service(settings)


def migrate() -> None:
    command.upgrade(alembic_config(), "head")
    asyncio.run(_after(Settings()))


if __name__ == "__main__":
    migrate()
