"""Scoped workspace API keys for the Simulora MCP server, Python SDK, and external workflows."""
from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from .access import IN_WORKSPACE, Admin, hashed
from .auth import Name
from .models import ApiToken, User

router = APIRouter(prefix=IN_WORKSPACE)
TokenRole = Literal["viewer", "planner"]
TOKEN_PREFIX = "sim_"


class NewToken(BaseModel):
    name: Name
    role: TokenRole = "planner"
    expires_in_days: int | None = Field(default=90, ge=1, le=365)


def generate_token() -> tuple[str, str, bytes]:
    """Return (raw_secret, display_prefix, sha256_hash)."""
    raw = f"{TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
    return raw, raw[:12], hashed(raw)


@router.get("/tokens")
async def list_tokens(at: Admin) -> list[dict]:
    async with at.sessions() as session:
        rows = await session.execute(
            select(ApiToken, User.name.label("created_by_name"))
            .join(User, User.id == ApiToken.created_by)
            .where(ApiToken.workspace_id == at.workspace_id)
            .order_by(ApiToken.created_at.desc())
        )
        return [{
            "id": t.id,
            "name": t.name,
            "role": t.role,
            "prefix": t.prefix,
            "created_by": who,
            "created_at": t.created_at,
            "expires_at": t.expires_at,
            "last_used_at": t.last_used_at,
        } for t, who in rows]


@router.post("/tokens", status_code=201)
async def create_token(body: NewToken, at: Admin) -> dict:
    """Create a workspace-scoped API key. The secret is returned once and never stored in plaintext."""
    raw, prefix, digest = generate_token()
    now = datetime.now(UTC)
    expires = now + timedelta(days=body.expires_in_days) if body.expires_in_days is not None else None
    item = ApiToken(
        id=uuid.uuid4(),
        workspace_id=at.workspace_id,
        created_by=at.user.id,
        name=body.name,
        role=body.role,
        prefix=prefix,
        token=digest,
        expires_at=expires,
    )
    async with at.sessions.begin() as session:
        session.add(item)
        at.note(session, f"created an API key ({body.name}, {body.role})")
    return {
        "id": item.id,
        "name": item.name,
        "role": item.role,
        "prefix": item.prefix,
        "token": raw,
        "created_at": now,
        "expires_at": expires,
    }


@router.delete("/tokens/{token_id}", status_code=204)
async def revoke_token(token_id: uuid.UUID, at: Admin) -> None:
    async with at.sessions.begin() as session:
        found = await at.find(session, ApiToken, token_id)
        if found is None:
            raise HTTPException(404, "There is no such API key.")
        name = found.name
        await session.execute(delete(ApiToken).where(ApiToken.id == token_id, ApiToken.workspace_id == at.workspace_id))
        at.note(session, f"revoked API key {name}")
