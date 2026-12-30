"""Signing in: first start, passwords, invitations, members and company accounts."""
import asyncio
import base64
import hashlib
import json
import os
import re
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import Signed, as_owner, new_workspace, person
from joserfc import jwt
from joserfc.jwk import RSAKey

from app.access import COOKIE, hashed
from app.auth import add_person
from app.db import make_engine, make_sessions
from app.main import create_app
from app.models import FIRST, User

pytestmark = pytest.mark.skipif(not os.environ.get("TEST_DB_PORT"), reason="no TEST_DB_PORT: needs PostgreSQL")
ANA = {"name": "Ana", "email": "Ana@Example.org ", "password": "correct horse battery"}


@pytest.fixture
def anyone(settings):
    with Signed(create_app(settings)) as c:
        yield c


def test_first_start_and_passwords(settings, caplog):
    """Runs first: later tests add people."""
    as_owner(settings, ("DELETE FROM users",))
    with Signed(create_app(settings)) as c:
        code = re.search(r"setup code: (\S+)", caplog.text)[1]
        assert c.get("/api/session").json()["setup"] is True
        assert c.post("/api/setup", json=ANA | {"code": "guess"}).status_code == 403
        assert c.post("/api/setup", json=ANA | {"code": code, "password": "short"}).status_code == 422
        r = c.post("/api/setup", json=ANA | {"code": code})
        assert r.status_code == 201 and "HttpOnly" in r.headers["set-cookie"] and "SameSite=lax" in r.headers["set-cookie"]
        me = c.get("/api/session").json()
        assert me["person"]["owner"] and me["person"]["email"] == "ana@example.org"
        assert [(w["name"], w["role"]) for w in me["workspaces"]] == [("Personal", "admin"), ("Team workspace", "admin")]
        assert c.post("/api/setup", json=ANA | {"code": code}).status_code == 409

        old = c.cookies[COOKIE]
        stored = as_owner(settings, ("SELECT password, token FROM users JOIN sign_ins ON user_id = id",))[0]
        assert stored["password"].startswith("$argon2id$") and old.encode() not in stored["token"]
        assert c.post("/api/me/password", json={"current": "wrong", "new": "another long password"}).status_code == 403
        assert c.post("/api/me/password", json={"current": ANA["password"], "new": "another long password"}).status_code == 204
        assert c.get("/api/session").json()["person"] and c.become(old).get("/api/session").json()["person"] is None

        c.cookies.clear()
        assert c.post("/api/sign-in", json=ANA).status_code == 401
        assert c.post("/api/sign-in", json={"email": "ANA@example.org", "password": "another long password"}).status_code == 200
        assert c.post("/api/sign-out").status_code == 204 and c.get("/api/packs").status_code == 401


def test_https_makes_cookies_secure(settings):
    _, token = person(settings)
    with Signed(create_app(settings.model_copy(update={"public_url": "https://plan.example"}))) as c:
        link = c.become(token).post("~/invitations", json={"role": "viewer"}).json()["token"]
        c.cookies.clear()
        r = c.post("/api/links/use", json={"token": link, "name": "S", "email": "s@example.org", "password": "long enough password"})
        assert "Secure" in r.headers["set-cookie"]


def test_guessing_is_stopped(anyone):
    wrong = {"email": "nobody@example.org", "password": "x"}
    assert [anyone.post("/api/sign-in", json=wrong).status_code for _ in range(11)] == [401] * 10 + [429]


def test_expired_sessions_and_other_websites(anyone, settings):
    id_, token = person(settings)
    anyone.become(token)
    for headers, status in (({"Origin": "https://evil.example"}, 403), ({"Origin": "null"}, 403), ({"Sec-Fetch-Site": "cross-site"}, 403),
                            ({"Origin": "http://testserver"}, 201), ({"Origin": "http://localhost:8080"}, 201)):
        assert anyone.post("~/conversations", headers=headers).status_code == status, headers
    as_owner(settings, ("UPDATE sign_ins SET expires_at = now() WHERE user_id = $1", id_))
    assert anyone.get("~/conversations").status_code == 401


def test_invitations_work_once(client, settings):
    token = client.post("~/invitations", json={"role": "planner"}).json()["token"]
    assert len(client.get("~/members").json()["invitations"]) == 1 and token not in client.get("~/members").text
    client.cookies.clear()
    assert client.post("/api/links/look", json={"token": token}).json() == {
        "kind": "invite", "workspace": "Team workspace", "role": "planner"}
    new = {"token": token, "name": "Ben", "email": "ben@example.org", "password": "long enough password"}
    assert client.post("/api/links/use", json={"token": token}).status_code == 422  # and it is not used up by that
    assert client.post("/api/links/use", json=new).status_code == 200
    assert [(w["name"], w["role"], w["personal"]) for w in client.get("/api/session").json()["workspaces"]] == [
        ("Personal", "admin", True), ("Team workspace", "planner", False)]
    assert client.post("/api/links/use", json=new | {"email": "c@example.org"}).status_code == 404
    old = client.become(person(settings)[1]).post("~/invitations", json={"role": "admin"}).json()["token"]
    as_owner(settings, ("UPDATE links SET expires_at = now()",))
    client.cookies.clear()
    assert client.post("/api/links/use", json=new | {"token": old, "email": "d@example.org"}).status_code == 404


def test_an_invitation_never_takes_over_an_account(client, settings):
    token = client.post("~/invitations", json={"role": "viewer"}).json()["token"]
    id_, there = person(settings, None)
    client.cookies.clear()
    taken = {"token": token, "name": "x", "email": f"{id_.hex}@example.org", "password": "long enough password"}
    assert client.post("/api/links/use", json=taken).status_code == 409
    assert client.become(there).post("/api/links/use", json={"token": token}).status_code == 200
    assert client.get("/api/session").json()["workspaces"][0]["role"] == "viewer"


def test_members(settings):
    with Signed(create_app(settings)) as c:
        c.workspace = new_workspace(settings, "Team")
        one, one_token = person(settings, "admin", c.workspace, name="One")
        two, two_token = person(settings, "viewer", c.workspace, name="Two")
        c.become(one_token)
        assert c.put(f"~/members/{one}", json={"role": "viewer"}).status_code == 409  # the last admin
        assert c.delete(f"~/members/{one}").status_code == 409 and c.post("~/leave").status_code == 409
        assert c.put(f"~/members/{two}", json={"role": "chief"}).status_code == 422
        assert c.put(f"~/members/{two}", json={"role": "admin"}).status_code == 200
        c.become(two_token)
        assert c.post("~/invitations", json={"role": "admin"}).status_code == 201
        c.become(one_token)
        assert c.delete(f"~/members/{two}").status_code == 204
        assert c.get("~/members").json()["invitations"] == []  # nor can they come back with a link of their own
        assert c.become(two_token).get("~/conversations").status_code == 404
        log = [(a["who"], a["what"]) for a in c.become(one_token).get("~/activity").json()]
        assert ("One", "made Two admin") in log and ("One", "removed Two") in log


def test_new_password_links_cannot_be_used_to_climb(settings):
    with Signed(create_app(settings)) as c:
        c.workspace = new_workspace(settings, "Climb")
        _, admin = person(settings, "admin", c.workspace)
        victim, _ = person(settings, "viewer", c.workspace)
        chief, chief_token = person(settings, "admin", c.workspace, owner=True)
        as_owner(settings, ("UPDATE users SET password = 'x' WHERE id = ANY($1::uuid[])", [victim, chief]))
        c.become(admin)
        assert c.post(f"~/members/{chief}/new-password").status_code == 403
        assert c.post(f"~/members/{victim}/new-password").status_code == 403  # it would open their personal workspace
        token = c.become(chief_token).post(f"~/members/{victim}/new-password").json()["token"]
        c.cookies.clear()
        assert c.post("/api/links/use", json={"token": token, "password": "a brand new password"}).status_code == 200
        assert c.get("/api/session").json()["person"]["id"] == str(victim)


def test_personal_workspaces_stay_personal(anyone, settings):
    async def make():
        engine = make_engine(settings)
        user = User(id=uuid.uuid4(), tenant_id=FIRST, email=f"{uuid.uuid4().hex}@example.org", name="Solo")
        async with make_sessions(engine).begin() as session:
            await add_person(session, user)
        await engine.dispose()
        return user.id
    solo = asyncio.run(make())
    token = uuid.uuid4().hex
    as_owner(settings, ("INSERT INTO sign_ins (token, user_id, expires_at) VALUES ($1, $2, now() + interval '1 hour')", hashed(token), solo))
    me = anyone.become(token).get("/api/session").json()
    [own] = me["workspaces"]
    assert own["personal"] and own["role"] == "admin" and not me["person"]["may_make_workspaces"]
    anyone.workspace = own["id"]
    assert anyone.post("~/conversations").status_code == 201
    for method, path, body in (("POST", "~/invitations", {"role": "viewer"}), ("POST", "~/leave", {}), ("PATCH", "~", {"name": "x"}),
                               ("DELETE", "~", {"name": "Personal"})):
        assert anyone.request(method, path, json=body).status_code == 409, path
    assert anyone.post("/api/workspaces", json={"name": "Mine"}).status_code == 403  # admin of nothing but their own
    for owner in (False, True):
        assert anyone.become(person(settings, "admin", owner=owner)[1]).get("~/conversations").status_code == 404


def test_team_admins_make_workspaces(client, settings):
    mine = client.post("/api/workspaces", json={"name": "Night shift"})
    assert mine.status_code == 201 and client.get("/api/session").json()["person"]["may_make_workspaces"]
    client.workspace = mine.json()["id"]
    assert client.post("~/invitations", json={"role": "planner"}).status_code == 201
    client.workspace = FIRST
    client.become(person(settings, "planner")[1])
    assert client.post("/api/workspaces", json={"name": "New"}).status_code == 403
    client.become(person(settings, None, owner=True)[1])
    made = client.post("/api/workspaces", json={"name": " New "}).json()
    assert [(w["name"], w["role"]) for w in client.get("/api/session").json()["workspaces"]] == [("New", "admin")]
    client.workspace = made["id"]
    assert client.patch("~", json={"name": "Newer"}).json()["name"] == "Newer"


class Provider(BaseHTTPRequestHandler):
    """A company sign-in service, reduced to what the app needs. It signs with a real key and checks the code challenge."""
    key, other = RSAKey.generate_key(2048, {"kid": "k", "use": "sig"}), RSAKey.generate_key(2048, {"kid": "k", "use": "sig"})
    codes, change, sign_with = {}, {}, None

    def log_message(self, *_):
        pass

    def reply(self, content, status=200):
        body = json.dumps(content).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        me = f"http://127.0.0.1:{self.server.server_port}"
        self.reply({"keys": [self.key.as_dict(private=False)]} if self.path == "/keys" else {
            "issuer": me, "authorization_endpoint": f"{me}/auth", "token_endpoint": f"{me}/token", "jwks_uri": f"{me}/keys"})

    def do_POST(self):
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
        asked, who = self.codes.pop(form["code"])
        made = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
        basic = base64.b64encode(b"planner:provider-secret").decode()
        if made != asked["code_challenge"] or self.headers["Authorization"] != f"Basic {basic}":
            return self.reply({"error": "invalid_grant"}, 400)
        claims = {"iss": f"http://127.0.0.1:{self.server.server_port}", "aud": "planner", "exp": int(time.time()) + 60,
                  "nonce": asked["nonce"], "sub": who, "name": "From Company", "email": "ana@example.org"} | self.change
        token = jwt.encode({"alg": "RS256", "kid": "k"}, claims, self.sign_with or self.key)
        self.reply({"access_token": "x", "token_type": "Bearer", "id_token": token})


@pytest.fixture
def company(client, settings):
    """Company sign-in is set up. Returns a function that goes through it and says where the browser ends up."""
    server = HTTPServer(("127.0.0.1", 0), Provider)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    issuer = f"http://127.0.0.1:{server.server_port}"
    client.become(person(settings, None, owner=True)[1])
    saved = client.put("/api/sso", json={"issuer": issuer, "client_id": "planner", "label": "Our company", "secret": "provider-secret"})
    assert saved.status_code == 200 and "provider-secret" not in saved.text
    client.cookies.clear()

    def go(who, steal=False, **start):
        r = client.post("/api/sso/start", json=start)
        r.raise_for_status()
        asked = {k: v[0] for k, v in parse_qs(urlsplit(r.json()["url"]).query).items()}
        code = uuid.uuid4().hex
        Provider.codes[code] = asked, who
        if steal:
            client.cookies.clear()
        back = client.get("/api/sso/callback", params={"state": asked["state"], "code": code}, follow_redirects=False)
        return back.headers["location"], asked["state"]
    yield go
    Provider.change, Provider.sign_with = {}, None
    server.shutdown()


def test_company_accounts_need_an_invitation_once(company, client, settings):
    assert client.get("/api/session").json()["sso"] == "Our company"
    assert company("u1")[0] == "/#/sso/unknown"  # although the email is that of the owner
    client.become(person(settings)[1])
    token = client.post("~/invitations", json={"role": "planner"}).json()["token"]
    client.cookies.clear()
    assert company("u1", purpose="invite", token=token)[0] == f"/#/w/{FIRST}"
    me = client.get("/api/session").json()
    assert me["person"]["name"] == "From Company" and me["person"]["email"] is None and [w["role"] for w in me["workspaces"]] == ["admin", "planner"]
    client.cookies.clear()
    assert company("u1")[0] == "/#/" and client.get("/api/session").json()["person"]["id"] == me["person"]["id"]
    client.cookies.clear()
    assert client.post("/api/sso/start", json={"purpose": "invite", "token": token}).status_code == 404  # used up


def test_company_account_joins_an_existing_one_only_from_inside(company, client, settings):
    id_, token = person(settings)
    assert client.post("/api/sso/start", json={"purpose": "connect"}).status_code == 401
    assert client.become(token) and company("u2", purpose="connect")[0] == "/#/account"
    client.cookies.clear()
    company("u2")
    assert client.get("/api/session").json()["person"]["id"] == str(id_)
    client.become(person(settings)[1])
    assert company("u2", purpose="connect")[0] == "/#/sso/taken"


def test_forged_answers_are_refused(company, client, settings):
    client.become(person(settings)[1])
    company("u3", purpose="connect")
    client.cookies.clear()
    assert company("u3", steal=True)[0] == "/#/sso/other-browser"
    for change in ({"nonce": "x"}, {"aud": "someone-else"}, {"iss": "https://evil.example"}, {"exp": 1}, {"azp": "other"}):
        Provider.change = change
        assert company("u3")[0] == "/#/sso/failed", change
    Provider.change, Provider.sign_with = {}, Provider.other
    assert company("u3")[0] == "/#/sso/failed"
    Provider.sign_with = None
    _, state = company("u3")
    client.cookies.set("simulora_sso", state)
    again = client.get("/api/sso/callback", params={"state": state, "code": "x"}, follow_redirects=False)
    assert again.headers["location"] == "/#/sso/expired"
    client.become(person(settings, None, owner=True)[1])
    assert client.put("/api/sso", json={"issuer": "http://sso.example", "client_id": "x"}).status_code == 422
