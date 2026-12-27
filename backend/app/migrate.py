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


def migrate() -> None:
    command.upgrade(alembic_config(), "head")
    asyncio.run(migrate_queue(Settings()))


if __name__ == "__main__":
    migrate()
