"""Who may do what. Every endpoint declares exactly one of: public, signed_in, team_admin, owner, needs(right)."""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request
from sqlalchemy import func, or_, select

from .config import Settings
from .db import make_sessions
from .models import Activity, ApiToken, Membership, SignIn, User, Workspace

COOKIE = "simulora_session"
TOKEN_ROLES = frozenset({"viewer", "planner"})
_TOUCH_EVERY = timedelta(minutes=5)


class Right(StrEnum):
    VIEW = "view"  # see plans and chats, export
    PLAN = "plan"  # chat, make and change plans, read data through connections
    UPLOAD = "upload"
    CONNECT = "connect"  # connect business systems
    ADMIN = "admin"  # members, AI model, activity, the workspace itself


ROLES = {"viewer": {Right.VIEW}, "planner": {Right.VIEW, Right.PLAN, Right.UPLOAD},
         "integrator": {Right.VIEW, Right.UPLOAD, Right.CONNECT}, "admin": set(Right)}


@dataclass
class Access:
    """One person in one workspace. Its sessions reach no other workspace."""
    user: User
    workspace_id: uuid.UUID
    role: str
    sessions: Any
    settings: Settings
    model: Any = None  # replaces the configured AI model in tests

    def can(self, right: Right) -> bool:
        return right in ROLES[self.role]

    async def find(self, session, kind, id_: uuid.UUID):
        """A row of this workspace, or None. The database checks the same once more."""
        row = await session.get(kind, id_)
        return row if row is not None and row.workspace_id == self.workspace_id else None

    def note(self, session, what: str) -> None:
        session.add(Activity(workspace_id=self.workspace_id, who=self.user.name, what=what[:300]))


def hashed(token: str) -> bytes:
    """For long random tokens only. Passwords use Argon2."""
    return hashlib.sha256(token.encode()).digest()


def _bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    return value.strip() if scheme.lower() == "bearer" and value.strip() else None


async def current_user(request: Request) -> User | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    async with request.app.state.sessions() as session:
        return await session.scalar(select(User).join(SignIn, SignIn.user_id == User.id).where(
            SignIn.token == hashed(token), SignIn.expires_at > func.now()))


async def _public() -> None:
    return None


async def _signed_in(request: Request) -> User:
    user = await current_user(request)
    if user is None:
        raise HTTPException(401, "Please sign in.")
    return user


async def _owner(request: Request) -> User:
    user = await _signed_in(request)
    if not user.owner:
        raise HTTPException(403, "Only the owner of the organisation can do this.")
    return user


async def may_make_workspaces(session, user: User) -> bool:
    """The owner, and everybody who is admin of a team. Being admin of one's own personal workspace does not count."""
    return user.owner or await session.scalar(select(Membership.user_id).join(
        Workspace, Workspace.id == Membership.workspace_id).where(
        Membership.user_id == user.id, Membership.role == "admin", Workspace.personal_for.is_(None)).limit(1)) is not None


async def _team_admin(request: Request) -> User:
    user = await _signed_in(request)
    async with request.app.state.sessions() as session:
        if not await may_make_workspaces(session, user):
            raise HTTPException(403, "Only an admin of a team can create workspaces. Ask one of yours.")
    return user


async def _from_token(workspace_id: uuid.UUID, right: Right, bearer: str, request: Request) -> Access:
    """Authenticate a workspace-scoped API token under PostgreSQL RLS."""
    state = request.app.state
    sessions = make_sessions(state.engine, workspace_id)
    now = datetime.now(UTC)
    async with sessions.begin() as session:
        row = (await session.execute(
            select(ApiToken, User).join(User, User.id == ApiToken.created_by).where(
                ApiToken.token == hashed(bearer),
                ApiToken.workspace_id == workspace_id,
                or_(ApiToken.expires_at.is_(None), ApiToken.expires_at > func.now()),
            )
        )).first()
        if row is None:
            raise HTTPException(401, "This API key is not valid for this workspace, or it has expired.")
        api_token, creator = row
        if api_token.role not in TOKEN_ROLES or right not in ROLES[api_token.role]:
            raise HTTPException(403, f"This API key ({api_token.role}) does not allow this.")
        if api_token.last_used_at is None or (now - api_token.last_used_at) > _TOUCH_EVERY:
            api_token.last_used_at = now
        role = api_token.role
    return Access(creator, workspace_id, role, sessions, state.settings, state.model)


def needs(right: Right):
    async def check(workspace_id: uuid.UUID, request: Request) -> Access:
        if bearer := _bearer(request):
            return await _from_token(workspace_id, right, bearer, request)
        user = await _signed_in(request)
        state = request.app.state
        async with state.sessions() as session:
            found = await session.get(Membership, (workspace_id, user.id))
        if found is None:  # the same answer whether or not it exists
            raise HTTPException(404, "There is no such workspace, or you are not a member.")
        if right not in ROLES[found.role]:
            raise HTTPException(403, f"Your role ({found.role}) does not allow this. Ask an admin of this workspace.")
        return Access(user, workspace_id, found.role, make_sessions(state.engine, workspace_id), state.settings, state.model)
    check.declares = right
    return Depends(check)


_public.declares, _signed_in.declares, _team_admin.declares, _owner.declares = "public", "signed_in", "team_admin", "owner"
public = Depends(_public)
SignedIn = Annotated[User, Depends(_signed_in)]
TeamAdmin = Annotated[User, Depends(_team_admin)]
Owner = Annotated[User, Depends(_owner)]
Viewer = Annotated[Access, needs(Right.VIEW)]
Planner = Annotated[Access, needs(Right.PLAN)]
Uploader = Annotated[Access, needs(Right.UPLOAD)]
Connector = Annotated[Access, needs(Right.CONNECT)]
Admin = Annotated[Access, needs(Right.ADMIN)]
IN_WORKSPACE = "/api/workspaces/{workspace_id}"
