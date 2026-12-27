"""Signing in with a password, first start, invitations and new passwords.

    python -m app.auth reset someone@example.org      prints a link for a new password
"""
from __future__ import annotations

import asyncio
import logging
import re
import secrets
import sys
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated
from urllib.parse import urlsplit

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import AfterValidator, BaseModel, Field, SecretStr
from sqlalchemy import delete, func, select, text

from .access import COOKIE, ROLES, SignedIn, current_user, hashed, may_make_workspaces, public
from .config import Settings
from .db import make_engine, make_sessions
from .models import FIRST, Activity, FailedSignIn, Link, Membership, SignIn, Tenant, User, Workspace

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
SIGNED_IN_FOR, INVITED_FOR, RESET_FOR = timedelta(days=14), timedelta(days=7), timedelta(days=1)
WINDOW, TRIES, TRIES_PER_ADDRESS = timedelta(minutes=15), 10, 100
_hasher, _slots = PasswordHasher(), asyncio.Semaphore(2)  # each check takes 64 MB
_NOBODY = _hasher.hash(secrets.token_hex())


def _email(value: str) -> str:
    value = value.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+", value):
        raise ValueError("Enter an email address.")
    return value


def _password(value: SecretStr) -> SecretStr:
    if not 12 <= len(value.get_secret_value()) <= 200:
        raise ValueError("Choose a password with at least 12 characters.")
    return value


def _name(value: str) -> str:
    if not value.strip():
        raise ValueError("Enter a name.")
    return value.strip()


Email = Annotated[str, Field(max_length=254), AfterValidator(_email)]
NewPassword = Annotated[SecretStr, AfterValidator(_password)]
Name = Annotated[str, Field(max_length=100), AfterValidator(_name)]


class Person(BaseModel):
    name: Name
    email: Email
    password: NewPassword


class FirstStart(Person):
    code: str = Field(max_length=200)


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: SecretStr = Field(max_length=200)


class Token(BaseModel):
    token: str = Field(max_length=200)


class UseLink(Token):
    name: Name | None = None
    email: Email | None = None
    password: NewPassword | None = None


class ChangePassword(BaseModel):
    current: SecretStr = Field(max_length=200)
    new: NewPassword


async def hash_password(password: SecretStr) -> str:
    async with _slots:
        return await asyncio.to_thread(_hasher.hash, password.get_secret_value())


async def password_fits(user: User | None, password: SecretStr) -> bool:
    """Takes the same time for people who do not exist."""
    def check() -> bool:
        try:
            return _hasher.verify((user and user.password) or _NOBODY, password.get_secret_value())
        except (VerificationError, InvalidHashError):
            return False
    async with _slots:
        return await asyncio.to_thread(check) and bool(user and user.password)


def new_link(kind: str, lasts: timedelta, **values) -> tuple[Link, str]:
    token = secrets.token_urlsafe(32)
    return Link(id=uuid.uuid4(), kind=kind, token=hashed(token), expires_at=datetime.now(UTC) + lasts,
                **{"data": {}} | values), token


async def take_link(session, token: str, *kinds: str, keep: bool = False) -> Link:
    """The link, used up unless `keep`. Two people cannot use the same one: the row is deleted in this transaction."""
    where = (Link.token == hashed(token), Link.kind.in_(kinds), Link.expires_at > func.now())
    found = await session.scalar(select(Link).where(*where) if keep else delete(Link).where(*where).returning(Link))
    if found is None:
        raise HTTPException(404, "This link has expired or was already used. Ask for a new one.")
    return found


async def start_session(session, user_id: uuid.UUID, request: Request, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    await session.execute(delete(SignIn).where(SignIn.expires_at < func.now()))
    session.add(SignIn(token=hashed(token), user_id=user_id, expires_at=datetime.now(UTC) + SIGNED_IN_FOR))
    set_cookie(request, response, COOKIE, token, SIGNED_IN_FOR)


def set_cookie(request: Request, response: Response, name: str, value: str, lasts: timedelta) -> None:
    response.set_cookie(name, value, max_age=int(lasts.total_seconds()), httponly=True, samesite="lax", path="/",
                        secure=urlsplit(request.app.state.settings.public_url).scheme == "https")


async def add_person(session, user: User) -> None:
    """Every new account goes through here, because everybody gets a personal workspace."""
    session.add(user)
    await session.flush()
    own = Workspace(id=uuid.uuid4(), tenant_id=user.tenant_id, name="Personal", personal_for=user.id)
    session.add(own)
    await session.flush()
    session.add(Membership(workspace_id=own.id, user_id=user.id, role="admin"))


async def join(session, link: Link, user: User) -> None:
    """Add someone to the workspace they were invited to. An invitation never lowers a role that is already there."""
    old = await session.get(Membership, (link.workspace_id, user.id))
    if old is None:
        session.add(Membership(workspace_id=link.workspace_id, user_id=user.id, role=link.data["role"]))
    elif ROLES[old.role] < ROLES[link.data["role"]]:
        old.role = link.data["role"]
    else:
        return
    await session.execute(text("SELECT set_config('app.workspace', :id, true)"), {"id": str(link.workspace_id)})
    session.add(Activity(workspace_id=link.workspace_id, who=user.name, what=f"joined as {link.data['role']}"))


async def offer_setup(sessions) -> None:
    """On first start, print the code that lets the first person in."""
    async with sessions.begin() as session:
        if await session.scalar(select(User.id).limit(1)):
            return
        await session.execute(delete(Link).where(Link.kind == "setup"))
        link, code = new_link("setup", timedelta(days=365))
        session.add(link)
    log.warning("Nobody can sign in yet. Open the app and create the first account with this setup code: %s", code)


@router.get("/session", dependencies=[public])
async def who_am_i(request: Request) -> dict:
    user = await current_user(request)
    async with request.app.state.sessions() as session:
        sso = await session.scalar(select(Tenant.sso).where(Tenant.id == FIRST))
        out = {"person": None, "workspaces": [], "sso": sso["label"] if sso else None,
               "setup": user is None and await session.scalar(select(User.id).limit(1)) is None}
        if user:
            rows = await session.execute(select(
                Workspace.id, Workspace.name, Membership.role, Workspace.personal_for.is_not(None).label("personal")).join(
                Membership, Membership.workspace_id == Workspace.id).where(Membership.user_id == user.id)
                .order_by(Workspace.personal_for.is_(None), Workspace.created_at, Workspace.name))
            out |= {"person": {"id": user.id, "name": user.name, "email": user.email, "owner": user.owner,
                               "has_password": user.password is not None, "has_sso": user.subject is not None,
                               "may_make_workspaces": await may_make_workspaces(session, user)},
                    "workspaces": [{**r._mapping, "rights": sorted(ROLES[r.role])} for r in rows]}
    return out


@router.post("/setup", status_code=201, dependencies=[public])
async def first_start(body: FirstStart, request: Request, response: Response) -> dict:
    """The first person owns the organisation and is admin of the workspace that holds everything made so far."""
    password = await hash_password(body.password)
    async with request.app.state.sessions.begin() as session:
        await session.execute(text("SELECT pg_advisory_xact_lock(4711)"))
        if await session.scalar(select(User.id).limit(1)):
            raise HTTPException(409, "This has already been set up. Please sign in.")
        try:
            await take_link(session, body.code.strip(), "setup")
        except HTTPException:
            raise HTTPException(403, "This is not the setup code. It is in the log of the service.") from None
        user = User(id=uuid.uuid4(), tenant_id=FIRST, email=body.email, name=body.name, password=password, owner=True)
        await add_person(session, user)
        for workspace in await session.scalars(select(Workspace.id).where(
                Workspace.tenant_id == FIRST, Workspace.personal_for.is_(None))):
            session.add(Membership(workspace_id=workspace, user_id=user.id, role="admin"))
        await start_session(session, user.id, request, response)
    return {"ok": True}


@router.post("/sign-in", dependencies=[public])
async def sign_in(body: Credentials, request: Request, response: Response) -> dict:
    sessions, email = request.app.state.sessions, body.email.strip().lower()
    who = {hashed(f"email:{email}"): TRIES, hashed(f"address:{request.client.host if request.client else ''}"): TRIES_PER_ADDRESS}
    async with sessions.begin() as session:
        await session.execute(delete(FailedSignIn).where(FailedSignIn.at < datetime.now(UTC) - WINDOW))
        for key, most in who.items():
            if (await session.scalar(select(func.count()).select_from(FailedSignIn).where(FailedSignIn.who == key))) >= most:
                raise HTTPException(429, "Too many attempts. Wait 15 minutes and try again.")
        session.add_all([FailedSignIn(who=key) for key in who])  # counted first, so that parallel attempts count too
        user = await session.scalar(select(User).where(User.email == email))
    if not await password_fits(user, body.password):
        raise HTTPException(401, "The email or password is not right.")
    async with sessions.begin() as session:
        await session.execute(delete(FailedSignIn).where(FailedSignIn.who == next(iter(who))))
        await start_session(session, user.id, request, response)
    return {"ok": True}


@router.post("/sign-out", status_code=204, dependencies=[public])
async def sign_out(request: Request, response: Response) -> None:
    if token := request.cookies.get(COOKIE):
        async with request.app.state.sessions.begin() as session:
            await session.execute(delete(SignIn).where(SignIn.token == hashed(token)))
    response.delete_cookie(COOKIE, path="/")


@router.post("/me/password", status_code=204)
async def change_password(body: ChangePassword, user: SignedIn, request: Request, response: Response) -> None:
    if not await password_fits(user, body.current):
        raise HTTPException(403, "The current password is not right.")
    new = await hash_password(body.new)
    async with request.app.state.sessions.begin() as session:
        (await session.get(User, user.id)).password = new
        await session.execute(delete(SignIn).where(SignIn.user_id == user.id))  # everywhere, also other browsers
        await start_session(session, user.id, request, response)


@router.post("/links/look", dependencies=[public])
async def look_at_link(body: Token, request: Request) -> dict:
    async with request.app.state.sessions() as session:
        link = await take_link(session, body.token, "invite", "reset", keep=True)
        if link.kind == "reset":
            return {"kind": "reset", "email": (await session.get(User, link.user_id)).email}
        return {"kind": "invite", "workspace": (await session.get(Workspace, link.workspace_id)).name, "role": link.data["role"]}


@router.post("/links/use", dependencies=[public])
async def use_link(body: UseLink, request: Request, response: Response) -> dict:
    """Accept an invitation, signed in or with a new account, or set a new password."""
    here = await current_user(request)
    password = await hash_password(body.password) if body.password else None
    async with request.app.state.sessions.begin() as session:
        link = await take_link(session, body.token, "invite", "reset")
        if link.kind == "reset":
            if password is None:
                raise HTTPException(422, "Choose a new password.")
            (await session.get(User, link.user_id)).password = password
            await session.execute(delete(SignIn).where(SignIn.user_id == link.user_id))
            await start_session(session, link.user_id, request, response)
            return {"workspace_id": None}
        if here is None:
            if not (body.name and body.email and password):
                raise HTTPException(422, "Enter your name, email and a password.")
            if await session.scalar(select(User.id).where(User.email == body.email)):
                raise HTTPException(409, "There is already an account with this email. Sign in first, then open the invitation again.")
            tenant = (await session.get(Workspace, link.workspace_id)).tenant_id
            here = User(id=uuid.uuid4(), tenant_id=tenant, email=body.email, name=body.name, password=password)
            await add_person(session, here)
            await start_session(session, here.id, request, response)
        await join(session, link, here)
        return {"workspace_id": link.workspace_id}


async def _print_reset(email: str) -> None:
    settings = Settings()
    engine = make_engine(settings)
    async with make_sessions(engine).begin() as session:
        user = await session.scalar(select(User).where(User.email == email.strip().lower()))
        if user is None:
            raise SystemExit("There is no account with this email.")
        link, token = new_link("reset", RESET_FOR, user_id=user.id)
        session.add(link)
    await engine.dispose()
    print(f"Works once, for one day: {settings.public_url}/#/link/{token}")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "reset":
        raise SystemExit(__doc__)
    asyncio.run(_print_reset(sys.argv[2]))
