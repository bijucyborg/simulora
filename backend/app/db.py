from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from .config import Settings


def make_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(settings.url(), pool_pre_ping=True)


def make_sessions(engine: AsyncEngine):
    return async_sessionmaker(engine, expire_on_commit=False)
