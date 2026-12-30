"""Who may do what, checked for every endpoint, and the wall between workspaces in the database."""
import os
import uuid

import asyncpg
import pytest
from conftest import as_owner, new_workspace, person
from fastapi.routing import APIRoute

from app.access import IN_WORKSPACE, ROLES, Right
from app.main import create_app
from app.models import FIRST, WALLED, Base

needs_db = pytest.mark.skipif(not os.environ.get("TEST_DB_PORT"), reason="no TEST_DB_PORT: needs PostgreSQL")
ALLOWED = {  # written out by hand, so that a wrong declaration in the code is noticed
    "PATCH ": "admin", "DELETE ": "admin", "GET /members": "admin", "PUT /members/{user_id}": "admin",
    "DELETE /members/{user_id}": "admin", "POST /members/{user_id}/new-password": "admin", "POST /invitations": "admin",
    "DELETE /invitations/{link_id}": "admin", "GET /activity": "admin", "PUT /model": "admin", "POST /model/test": "admin",
    "GET /model": "view", "GET /packs": "view", "GET /tokens": "admin", "POST /tokens": "admin", "DELETE /tokens/{token_id}": "admin",
    "GET /conversations": "view", "GET /conversations/{conversation_id}": "view",
    "GET /conversations/{conversation_id}/scenarios": "view", "GET /compare": "view", "GET /runs/{run_id}": "view",
    "GET /runs/{run_id}/export.xlsx": "view", "POST /runs/{run_id}/check": "view", "GET /runs/{run_id}/record": "view",
    "GET /conversations/{conversation_id}/answers/{place}/record": "plan", "POST /runs/{run_id}/repeat": "plan", "GET /systems": "view", "GET /systems/kinds": "view",
    "POST /conversations": "plan", "POST /conversations/{conversation_id}/messages": "plan", "POST /demos": "plan",
    "POST /scenarios/{scenario_id}/changes": "plan", "POST /scenarios/{scenario_id}/runs": "plan", "POST /runs": "plan",
    "POST /systems/plan": "plan", "POST /scenarios/{scenario_id}/refresh": "plan",
    "POST /systems": "connect", "PUT /systems/{system_id}": "connect", "DELETE /systems/{system_id}": "connect",
    "POST /systems/test": "connect", "GET /systems/{system_id}/collections": "connect", "PUT /systems/{system_id}/readable": "connect",
    "POST /files": "upload", "DELETE /files/{system_id}": "upload", "GET /data-sets": "view", "DELETE /data-sets/{data_set_id}": "plan", "POST /leave": "signed_in"}
PUBLIC = {"GET /health/live", "GET /health/ready", "GET /api/session", "POST /api/setup", "POST /api/sign-in", "POST /api/sign-out",
          "POST /api/links/look", "POST /api/links/use", "POST /api/sso/start", "GET /api/sso/callback"}


def endpoints():
    from app import auth, chat, connections, plans, sso, systems, tokens, workspaces
    inner = [r for m in (auth, sso, workspaces, tokens, chat, plans, systems, connections) for r in m.router.routes]
    direct = [r for r in create_app().routes if isinstance(r, APIRoute) and r.path not in {x.path for x in inner}]
    for r in [*inner, *direct]:
        declared = [d.call.declares for d in r.dependant.dependencies if hasattr(d.call, "declares")]
        for method in r.methods:
            yield method, r.path, declared


def test_every_endpoint_declares_who_may_use_it():
    found = list(endpoints())
    assert len(found) == len({f[:2] for f in found}) > 40
    for method, path, declared in found:
        assert len(declared) == 1, (method, path)
        if path.startswith(IN_WORKSPACE):
            assert declared[0] == ALLOWED[f"{method} {path.removeprefix(IN_WORKSPACE)}"], (method, path)
        else:
            assert (declared[0] == "public") == (f"{method} {path}" in PUBLIC), (method, path)


def test_roles_are_as_promised():
    assert {k: "".join(r[0] for r in Right if r in v) for k, v in ROLES.items()} == {
        "viewer": "v", "planner": "vpu", "integrator": "vuc", "admin": "vpuca"}


@needs_db
def test_every_endpoint_with_every_role_and_a_stranger(client, settings):
    people = {role: person(settings, role)[1] for role in ROLES} | {
        "stranger": person(settings, "admin", new_workspace(settings))[1], "owner elsewhere": person(settings, None, owner=True)[1]}
    for method, path, [right] in list(endpoints()):
        url = path.replace("{workspace_id}", str(FIRST))
        for name in ("user_id", "link_id", "token_id", "conversation_id", "scenario_id", "run_id", "system_id", "data_set_id"):
            url = url.replace("{" + name + "}", str(uuid.uuid4()))
        if right == "public":
            continue
        client.cookies.clear()
        assert client.request(method, url, json={}).status_code == 401, (method, path)
        if right in ("signed_in", "team_admin", "owner"):
            continue
        for who, token in people.items():
            status = client.become(token).request(method, url, json={}).status_code
            if who not in ROLES:
                assert status == 404, (who, method, path)
            elif right in ROLES[who]:
                assert status not in (401, 403), (who, method, path, status)
            else:
                assert status == 403, (who, method, path, status)


@needs_db
@pytest.mark.usefixtures("worker")
def test_ids_from_another_workspace_open_nothing(client, settings):
    made = client.post("~/demos", json={"pack": "load_planning"}).json()
    run = client.get(f"~/conversations/{made['conversation_id']}/scenarios").json()[0]["run"]["id"]
    client.workspace = new_workspace(settings)
    client.become(person(settings, "admin", client.workspace)[1])
    assert client.get("~/conversations").json() == []
    assert client.get(f"~/conversations/{made['conversation_id']}").status_code == 404
    assert client.get(f"~/conversations/{made['conversation_id']}/scenarios").json() == []
    assert client.get(f"~/runs/{run}").status_code == 404
    assert client.post(f"~/scenarios/{made['scenario_id']}/runs").status_code == 404


@needs_db
async def test_the_database_keeps_workspaces_apart(settings):
    """Straight to the database, as the service would with a forgotten filter."""
    assert {t.name for t in Base.metadata.sorted_tables if "workspace_id" in t.c} == {*WALLED, "memberships", "links"}
    c = await asyncpg.connect(**settings.asyncpg_args())
    try:
        role = await c.fetchrow("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        assert tuple(role) == (False, False)
        other = uuid.uuid4()
        await c.execute("INSERT INTO workspaces (id, tenant_id, name) VALUES ($1, $2, 'x')", other, FIRST)
        for table in WALLED:
            assert await c.fetchval("SELECT relrowsecurity FROM pg_class WHERE relname = $1", table)
        async with c.transaction():
            await c.execute("SELECT set_config('app.workspace', $1, true)", str(FIRST))
            await c.execute("INSERT INTO activity (workspace_id, who, what) VALUES ($1, 'a', 'b')", FIRST)
            assert await c.fetchval("SELECT count(*) FROM activity") >= 1
        assert await c.fetchval("SELECT count(*) FROM activity") == 0  # no workspace chosen: nothing at all
        async with c.transaction():
            await c.execute("SELECT set_config('app.workspace', $1, true)", str(other))
            assert await c.fetchval("SELECT count(*) FROM activity") == 0
            assert await c.execute("DELETE FROM activity") == "DELETE 0"
        for sql in (f"INSERT INTO activity (workspace_id, who, what) VALUES ('{FIRST}', 'a', 'b')", "SET ROLE simulora",
                    "ALTER TABLE activity DISABLE ROW LEVEL SECURITY", "DELETE FROM alembic_version"):
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await c.execute(sql)
    finally:
        await c.close()


@needs_db
def test_connections_show_addresses_only_to_those_who_connect(client, settings):
    client.post("~/systems", json={"name": "S", "kind": "rest_workforce", "secret": "k", "settings": {"url": "https://hr.example"}})
    assert client.get("~/systems").json()[0]["settings"]["url"] == "https://hr.example"
    client.put("~/model", json={"choice": {"provider": "compatible", "model": "m", "endpoint": "https://ai.example/v1"}, "key": "k"})
    client.become(person(settings, "planner")[1])
    assert "hr.example" not in client.get("~/systems").text and client.get("~/systems").json()[0]["name"] == "S"
    assert client.get("~/model").json()["choice"] == {"provider": "compatible", "model": "m"}


@needs_db
def test_deleting_a_workspace_deletes_everything_in_it(client, settings):
    client.workspace = new_workspace(settings, "Old one")
    client.become(person(settings, "admin", client.workspace)[1])
    client.post("~/demos", json={"pack": "load_planning"}).raise_for_status()
    assert client.request("DELETE", "~", json={"name": "old one"}).status_code == 422
    assert client.request("DELETE", "~", json={"name": "Old one"}).status_code == 204
    for table in ("runs", "scenarios", "conversations"):
        assert as_owner(settings, (f"SELECT count(*) FROM {table} WHERE workspace_id = $1", client.workspace))[0][0] == 0
