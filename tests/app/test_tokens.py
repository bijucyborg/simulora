"""Scoped workspace API keys: generation, Bearer authentication, RLS isolation, role bounds, and revocation."""
from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pytest
from conftest import as_owner, new_workspace, person
from pydantic import ValidationError

from app.access import TOKEN_ROLES, hashed
from app.models import WALLED
from app.tokens import TOKEN_PREFIX, NewToken, generate_token

needs_db = pytest.mark.skipif(not os.environ.get("TEST_DB_PORT"), reason="no TEST_DB_PORT: needs PostgreSQL")


def test_token_generation_and_schema():
    raw, prefix, digest = generate_token()
    assert raw.startswith(TOKEN_PREFIX) and len(raw) > 36
    assert prefix == raw[:12]
    assert digest == hashed(raw) and digest != raw.encode()
    assert "api_tokens" in WALLED
    assert TOKEN_ROLES == frozenset({"viewer", "planner"})
    with pytest.raises(ValidationError):
        NewToken(name="Too powerful", role="admin")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        NewToken(name="Bad expiry", role="viewer", expires_in_days=400)


@needs_db
def test_api_token_lifecycle_roles_and_workspace_isolation(client, settings):
    # Create viewer and planner API keys as admin
    viewer = client.post("~/tokens", json={"name": "BI Reader", "role": "viewer", "expires_in_days": 30})
    assert viewer.status_code == 201
    v_data = viewer.json()
    assert v_data["token"].startswith(TOKEN_PREFIX)
    assert v_data["prefix"] == v_data["token"][:12]

    planner = client.post("~/tokens", json={"name": "MCP Agent", "role": "planner", "expires_in_days": None})
    assert planner.status_code == 201
    p_data = planner.json()

    # Plaintext secret is never listed back
    listed = client.get("~/tokens").json()
    assert len(listed) >= 2 and all("token" not in item for item in listed)

    # Switch to unauthenticated browser cookie, authenticate strictly via Bearer header
    client.cookies.clear()
    v_hdr = {"Authorization": f"Bearer {v_data['token']}"}
    p_hdr = {"Authorization": f"Bearer {p_data['token']}"}

    # Viewer token can read packs & conversations, cannot plan or view admin endpoints
    assert client.get("~/packs", headers=v_hdr).status_code == 200
    assert client.get("~/conversations", headers=v_hdr).status_code == 200
    assert client.post("~/demos", json={"pack": "load_planning"}, headers=v_hdr).status_code == 403
    assert client.get("~/tokens", headers=v_hdr).status_code == 403

    # Planner token can plan, still cannot manage members or tokens
    assert client.post("~/demos", json={"pack": "load_planning"}, headers=p_hdr).status_code == 201
    assert client.get("~/members", headers=p_hdr).status_code == 403
    assert client.get("~/tokens", headers=p_hdr).status_code == 403

    # Cross-workspace isolation: token for workspace A is rejected on workspace B
    other = new_workspace(settings, "Other workspace")
    assert client.get(f"/api/workspaces/{other}/packs", headers=p_hdr).status_code == 401

    # Expired token is rejected
    expired = datetime.now(UTC) - timedelta(minutes=1)
    as_owner(settings, ("UPDATE api_tokens SET expires_at = $1 WHERE id = $2", expired, v_data["id"]))
    assert client.get("~/packs", headers=v_hdr).status_code == 401

    # Revoke planner token as admin, verify immediate rejection
    client.become(person(settings, "admin")[1])
    assert client.delete(f"~/tokens/{p_data['id']}").status_code == 204
    client.cookies.clear()
    assert client.get("~/packs", headers=p_hdr).status_code == 401
