"""Workspaces: their members, invitations and record of changes."""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import delete, func, or_, select

from .access import IN_WORKSPACE, Admin, SignedIn, TeamAdmin
from .auth import INVITED_FOR, RESET_FOR, Name, new_link
from .models import Activity, Link, Membership, User, Workspace

router = APIRouter()
Role = Literal["viewer", "planner", "integrator", "admin"]


class Named(BaseModel):
    name: Name


class WithRole(BaseModel):
    role: Role


async def _for_a_team(session, workspace_id: uuid.UUID) -> Workspace:
    """Personal workspaces stay with one person: no members, no invitations, no leaving, renaming or deleting."""
    found = await session.get(Workspace, workspace_id)
    if found is not None and found.personal_for is not None:
        raise HTTPException(409, "This is a personal workspace. Create a workspace for your team to work together.")
    return found


@router.post("/api/workspaces", status_code=201)
async def create(body: Named, user: TeamAdmin, request: Request) -> dict:
    """A workspace for a team. Its maker is the first admin."""
    async with request.app.state.sessions.begin() as session:
        new = Workspace(id=uuid.uuid4(), tenant_id=user.tenant_id, name=body.name)
        session.add(new)
        await session.flush()
        session.add(Membership(workspace_id=new.id, user_id=user.id, role="admin"))
    return {"id": new.id, "name": new.name}


@router.patch(IN_WORKSPACE)
async def rename(body: Named, at: Admin) -> dict:
    async with at.sessions.begin() as session:
        (await _for_a_team(session, at.workspace_id)).name = body.name
        at.note(session, f"renamed the workspace to {body.name}")
    return {"id": at.workspace_id, "name": body.name}


@router.delete(IN_WORKSPACE, status_code=204)
async def remove(body: Named, at: Admin) -> None:
    """Deletes everything in it for good. Its name must be repeated, so that this cannot happen by accident."""
    async with at.sessions.begin() as session:
        found = await _for_a_team(session, at.workspace_id)
        if body.name != found.name:
            raise HTTPException(422, "Type the name of the workspace exactly as it is shown.")
        await session.execute(delete(Workspace).where(Workspace.id == at.workspace_id))


@router.get(f"{IN_WORKSPACE}/members")
async def members(at: Admin) -> dict:
    async with at.sessions() as session:
        people = await session.execute(select(User.id, User.name, User.email, Membership.role).join(
            Membership, Membership.user_id == User.id).where(Membership.workspace_id == at.workspace_id).order_by(User.name))
        links = await session.scalars(select(Link).where(
            Link.workspace_id == at.workspace_id, Link.kind == "invite", Link.expires_at > func.now()).order_by(Link.expires_at))
        return {"members": [dict(r._mapping) for r in people],
                "invitations": [{"id": x.id, "role": x.data["role"], "expires_at": x.expires_at} for x in links]}


async def _keep_an_admin(session, at: Admin, user_id: uuid.UUID) -> Membership:
    """The membership of someone who is about to lose their role. Two admins cannot remove each other at once."""
    rows = {m.user_id: m for m in await session.scalars(
        select(Membership).where(Membership.workspace_id == at.workspace_id).with_for_update())}
    if user_id not in rows:
        raise HTTPException(404, "This person is not a member.")
    if rows.get(at.user.id) is None or rows[at.user.id].role != "admin":  # changed while we waited
        raise HTTPException(403, "You are no longer an admin of this workspace.")
    if not any(m.role == "admin" for k, m in rows.items() if k != user_id):
        raise HTTPException(409, "A workspace needs at least one admin. Make someone else admin first.")
    return rows[user_id]


async def _forget_links(session, at: Admin, user_id: uuid.UUID) -> None:
    """Someone who is no longer admin must not keep a way in through an invitation of their own."""
    await session.execute(delete(Link).where(
        Link.created_by == user_id, or_(Link.workspace_id == at.workspace_id, Link.kind == "reset")))


@router.put(f"{IN_WORKSPACE}/members/{{user_id}}")
async def change_role(user_id: uuid.UUID, body: WithRole, at: Admin) -> dict:
    async with at.sessions.begin() as session:
        if body.role == "admin":
            m = await session.get(Membership, (at.workspace_id, user_id))
            if m is None:
                raise HTTPException(404, "This person is not a member.")
        else:
            m = await _keep_an_admin(session, at, user_id)
            await _forget_links(session, at, user_id)
        m.role = body.role
        at.note(session, f"made {(await session.get(User, user_id)).name} {body.role}")
    return {"role": body.role}


@router.delete(f"{IN_WORKSPACE}/members/{{user_id}}", status_code=204)
async def remove_member(user_id: uuid.UUID, at: Admin) -> None:
    async with at.sessions.begin() as session:
        await session.delete(await _keep_an_admin(session, at, user_id))
        await _forget_links(session, at, user_id)
        at.note(session, f"removed {(await session.get(User, user_id)).name}")


@router.post(f"{IN_WORKSPACE}/invitations", status_code=201)
async def invite(body: WithRole, at: Admin) -> dict:
    """The token is shown once. Whoever has it can join, so it must be sent to one person only."""
    async with at.sessions.begin() as session:
        await _for_a_team(session, at.workspace_id)
        link, token = new_link("invite", INVITED_FOR, workspace_id=at.workspace_id, created_by=at.user.id, data={"role": body.role})
        session.add(link)
        at.note(session, f"created an invitation for a {body.role}")
    return {"token": token, "expires_at": link.expires_at}


@router.delete(f"{IN_WORKSPACE}/invitations/{{link_id}}", status_code=204)
async def withdraw(link_id: uuid.UUID, at: Admin) -> None:
    async with at.sessions.begin() as session:
        await session.execute(delete(Link).where(Link.id == link_id, Link.workspace_id == at.workspace_id, Link.kind == "invite"))
        at.note(session, "withdrew an invitation")


@router.post(f"{IN_WORKSPACE}/members/{{user_id}}/new-password", status_code=201)
async def new_password(user_id: uuid.UUID, at: Admin) -> dict:
    """A link for a new password. It opens the whole account, with the personal workspace in it, so only the owner of the
    organisation gets one for somebody else, and never for another owner."""
    async with at.sessions.begin() as session:
        person = await session.get(User, user_id)
        if person is None or await session.get(Membership, (at.workspace_id, user_id)) is None:
            raise HTTPException(404, "This person is not a member.")
        if person.id != at.user.id and (person.owner or not at.user.owner):
            raise HTTPException(403, "Only the owner of the organisation can do this, because it also opens their personal workspace.")
        if person.password is None:
            raise HTTPException(409, "This person signs in with a company account and has no password here.")
        link, token = new_link("reset", RESET_FOR, user_id=user_id, created_by=at.user.id)
        session.add(link)
        at.note(session, f"created a new password link for {person.name}")
    return {"token": token, "expires_at": link.expires_at}


@router.post(f"{IN_WORKSPACE}/leave", status_code=204)
async def leave(workspace_id: uuid.UUID, user: SignedIn, request: Request) -> None:
    async with request.app.state.sessions.begin() as session:
        if await session.get(Membership, (workspace_id, user.id)):
            await _for_a_team(session, workspace_id)
        rows = {m.user_id: m for m in await session.scalars(
            select(Membership).where(Membership.workspace_id == workspace_id).with_for_update())}
        if user.id not in rows:
            raise HTTPException(404, "There is no such workspace, or you are not a member.")
        if not any(m.role == "admin" for k, m in rows.items() if k != user.id):
            raise HTTPException(409, "A workspace needs at least one admin. Make someone else admin first, or delete it.")
        await session.delete(rows[user.id])


@router.get(f"{IN_WORKSPACE}/activity")
async def activity(at: Admin) -> list[dict]:
    async with at.sessions() as session:
        rows = await session.scalars(select(Activity).where(Activity.workspace_id == at.workspace_id).order_by(Activity.id.desc()).limit(200))
        return [{"who": r.who, "what": r.what, "at": r.at} for r in rows]
