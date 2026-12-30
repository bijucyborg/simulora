"""Database sessions. A session is opened for one workspace, and the database shows it nothing else."""
from __future__ import annotations

import uuid

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session

from .config import Settings

APP_ROLE = "simulora_app"  # what the service signs in as: no superuser, not the owner of the tables


def make_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(settings.url(), pool_pre_ping=True)


def make_sessions(engine: AsyncEngine, workspace_id: uuid.UUID | None = None):
    """Without a workspace: accounts and workspaces only."""
    return async_sessionmaker(engine, expire_on_commit=False, info={"workspace": workspace_id})


@event.listens_for(Session, "after_begin")
def _enter(session: Session, transaction, connection) -> None:
    if workspace := session.info.get("workspace"):  # until the end of this transaction
        connection.execute(text("SELECT set_config('app.workspace', :id, true)"), {"id": str(workspace)})
