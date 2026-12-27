"""Database tables. Every table belongs to a tenant, so hosted versions can separate customers."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import ClassVar

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

DEFAULT_TENANT = uuid.UUID("00000000-0000-0000-0000-000000000001")


class Base(DeclarativeBase):
    type_annotation_map: ClassVar = {dict: JSONB, list: JSONB, datetime: DateTime(timezone=True)}


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))


class ModelSettings(Base):
    """Which AI model a tenant uses. The key is encrypted and never leaves the service."""
    __tablename__ = "model_settings"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), primary_key=True)
    choice: Mapped[dict]
    secret: Mapped[bytes | None]


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    turns: Mapped[int] = mapped_column(default=0)
    history: Mapped[list] = mapped_column(default=list)  # what the model sees
    messages: Mapped[list] = mapped_column(default=list)  # what the user sees
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class System(Base):
    """A connected business system. The password or key is encrypted and never leaves the service."""
    __tablename__ = "systems"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(50))
    settings: Mapped[dict]
    secret: Mapped[bytes]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class SavedScenario(Base):
    """Never altered once it has been planned: a change then makes a copy."""
    __tablename__ = "scenarios"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id"), index=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("scenarios.id"))
    pack: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(200))
    data: Mapped[dict]
    origin: Mapped[dict | None]  # the systems the data was read from, when, and what was left out
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Run(Base):
    """One request to plan a scenario, or to stress-test an earlier plan again (base_run_id)."""
    __tablename__ = "runs"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    pack: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    scenario: Mapped[dict]
    scenario_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("scenarios.id"), index=True)
    base_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id"))
    simulation: Mapped[dict | None]
    result: Mapped[dict | None]
    error: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    finished_at: Mapped[datetime | None]
