"""Database tables. An organisation (tenant) holds workspaces; plans, chats and connections belong to one workspace.

Tables with a workspace_id column in WALLED are also protected by the database itself: see migration 0004 and db.py.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import ClassVar

from sqlalchemy import BigInteger, DateTime, ForeignKey, Identity, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

FIRST = uuid.UUID(int=1)  # the organisation of this installation, and its first workspace
WALLED = ("model_settings", "conversations", "systems", "uploads", "data_sets", "scenarios", "runs", "activity", "api_tokens")


class Base(DeclarativeBase):
    type_annotation_map: ClassVar = {dict: JSONB, list: JSONB, datetime: DateTime(timezone=True)}


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    sso: Mapped[dict | None]  # issuer, client_id and the text on the button
    sso_secret: Mapped[bytes | None]


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    # Set: the personal workspace of this person. Nobody else can ever join it.
    personal_for: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class User(Base):
    """Signs in with a password, a company account (issuer and subject), or both."""
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("issuer", "subject"),)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    email: Mapped[str | None] = mapped_column(String(254), unique=True)  # lower case; only typed ones, never from SSO
    name: Mapped[str] = mapped_column(String(100))
    password: Mapped[str | None]  # an Argon2 hash
    issuer: Mapped[str | None]
    subject: Mapped[str | None]
    owner: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Membership(Base):
    __tablename__ = "memberships"
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    role: Mapped[str] = mapped_column(String(20))


class SignIn(Base):
    """A browser that is signed in. Only a hash of its cookie is kept."""
    __tablename__ = "sign_ins"
    token: Mapped[bytes] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime]


class Link(Base):
    """A secret that works once: first start, invitation, new password, or a company sign-in under way. Kept as a hash."""
    __tablename__ = "links"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(20))
    token: Mapped[bytes] = mapped_column(unique=True)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))  # whom it is for
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    data: Mapped[dict] = mapped_column(default=dict)
    expires_at: Mapped[datetime]


class FailedSignIn(Base):
    __tablename__ = "failed_sign_ins"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    who: Mapped[bytes] = mapped_column(index=True)  # a hash of the email or network address
    at: Mapped[datetime] = mapped_column(server_default=func.now())


class Activity(Base):
    """Who changed what in a workspace: members, connections and settings."""
    __tablename__ = "activity"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    who: Mapped[str] = mapped_column(String(100))
    what: Mapped[str] = mapped_column(String(300))
    at: Mapped[datetime] = mapped_column(server_default=func.now())


class ModelSettings(Base):
    """Which AI model a workspace uses. The key is encrypted and never leaves the service."""
    __tablename__ = "model_settings"
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    choice: Mapped[dict]
    secret: Mapped[bytes | None]


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    turns: Mapped[int] = mapped_column(default=0)
    history: Mapped[list] = mapped_column(default=list)  # what the model sees
    messages: Mapped[list] = mapped_column(default=list)  # what the user sees
    draft: Mapped[dict | None]  # data matched so far, before it becomes a scenario
    records: Mapped[dict | None] = mapped_column(deferred=True)  # place of an answer in messages: every raw call behind it
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class System(Base):
    """A connected business system. The password or key is encrypted and never leaves the service."""
    __tablename__ = "systems"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(50))
    settings: Mapped[dict]
    secret: Mapped[bytes]
    readable: Mapped[list | None]  # what the assistant may read by itself, as {id, label}; nothing until somebody chooses
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Upload(Base):
    """The content of an uploaded file, which is otherwise a system like any other."""
    __tablename__ = "uploads"
    system_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("systems.id", ondelete="CASCADE"), primary_key=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    content: Mapped[bytes]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class DataSet(Base):
    """How the data for a kind of plan was found in the connected systems, confirmed by a person and used again."""
    __tablename__ = "data_sets"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    request: Mapped[dict]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    used_at: Mapped[datetime] = mapped_column(server_default=func.now())


class SavedScenario(Base):
    """Never altered once it has been planned: a change then makes a copy."""
    __tablename__ = "scenarios"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id"), index=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("scenarios.id"))
    pack: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(200))
    data: Mapped[dict]
    origin: Mapped[dict | None]  # the systems the data was read from, when, and what was left out
    filled: Mapped[dict | None]  # "assumed": values the assistant filled in by itself; "people_from": the system they came from
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Run(Base):
    """One request to plan a scenario, or to stress-test an earlier plan again (base_run_id)."""
    __tablename__ = "runs"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    pack: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    scenario: Mapped[dict]
    scenario_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("scenarios.id"), index=True)
    base_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runs.id"))
    simulation: Mapped[dict | None]
    result: Mapped[dict | None]
    record: Mapped[dict | None] = mapped_column(deferred=True)  # raw solver settings and logs, only read when somebody asks
    error: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    finished_at: Mapped[datetime | None]


class ApiToken(Base):
    """A scoped API key for one workspace (MCP server, SDK, scripts). Stored only as a SHA-256 hash."""
    __tablename__ = "api_tokens"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20))
    prefix: Mapped[str] = mapped_column(String(16))
    token: Mapped[bytes] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime | None]
    last_used_at: Mapped[datetime | None]
