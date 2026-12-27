"""Signing in with a company account through OpenID Connect (Microsoft Entra, Google, Okta, Keycloak and others).

People are recognised by issuer and subject, never by email: an email can be changed or claimed by someone else.
A company account alone opens nothing. The first time, it needs an invitation or a person who is already signed in.
"""
from __future__ import annotations

import secrets
import uuid
from datetime import timedelta
from typing import Literal
from urllib.parse import urlsplit

import httpx
from authlib.integrations.httpx_client import AsyncOAuth2Client
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from joserfc import jwt
from joserfc.jwk import KeySet
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select

from .access import Owner, current_user, public
from .auth import Name, join, new_link, set_cookie, start_session, take_link
from .models import FIRST, Link, Tenant, User, Workspace
from .secrets import SecretError, decrypt, encrypt

router = APIRouter(prefix="/api")
UNDER_WAY, COOKIE = timedelta(minutes=10), "orsimul_sso"
ALGORITHMS = ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512"]


class SsoError(Exception):
    """Safe to show."""


class SsoInput(BaseModel):
    issuer: str = Field(max_length=500)
    client_id: str = Field(min_length=1, max_length=300)
    label: Name = "Company account"
    secret: SecretStr | None = Field(default=None, description="Leave out to keep the stored one")


class Start(BaseModel):
    purpose: Literal["sign_in", "invite", "connect"] = "sign_in"
    token: str = Field(default="", max_length=200, description="Of the invitation")


def _safe(url: object) -> str:
    """https only, except for a provider on this very machine."""
    parts = urlsplit(str(url))
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1")):
        raise SsoError("The address of the sign-in service must start with https.")
    return str(url)


async def _json(client: httpx.AsyncClient, url: str) -> dict:
    try:
        r = await client.get(_safe(url), headers={"Accept": "application/json"})
        found = r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        found = None
    if not isinstance(found, dict):
        raise SsoError("The sign-in service did not answer as expected. Check its address.")
    return found


async def _discover(issuer: str) -> dict:
    async with httpx.AsyncClient(timeout=15) as client:
        about = await _json(client, f"{issuer.rstrip('/')}/.well-known/openid-configuration")
    if about.get("issuer") != issuer:
        raise SsoError(f"The sign-in service calls itself {str(about.get('issuer'))[:200]!r}. Enter exactly this address.")
    for k in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        _safe(about.get(k))
    return about


def _return_address(request: Request) -> str:
    return f"{request.app.state.settings.public_url.rstrip('/')}/api/sso/callback"


def _client(request: Request, sso: dict, secret: bytes | None) -> AsyncOAuth2Client:
    key = decrypt(request.app.state.settings, secret).get_secret_value() if secret else None
    return AsyncOAuth2Client(sso["client_id"], key, scope="openid profile email", redirect_uri=_return_address(request),
                             token_endpoint_auth_method="client_secret_basic" if key else "none",
                             code_challenge_method="S256", timeout=15)


@router.get("/sso")
async def get_sso(user: Owner, request: Request) -> dict:
    async with request.app.state.sessions() as session:
        t = await session.get(Tenant, user.tenant_id)
    return {"settings": t.sso, "has_secret": t.sso_secret is not None, "return_address": _return_address(request)}


@router.put("/sso")
async def save_sso(body: SsoInput, user: Owner, request: Request) -> dict:
    try:
        await _discover(body.issuer.strip())
        async with request.app.state.sessions.begin() as session:
            t = await session.get(Tenant, user.tenant_id)
            given = body.secret and body.secret.get_secret_value()
            if given:
                t.sso_secret = encrypt(request.app.state.settings, body.secret)
            elif t.sso and (t.sso["issuer"], t.sso["client_id"]) != (body.issuer.strip(), body.client_id.strip()):
                t.sso_secret = None  # a stored secret is never sent to another address
            t.sso = {"issuer": body.issuer.strip(), "client_id": body.client_id.strip(), "label": body.label}
    except (SsoError, SecretError) as error:
        raise HTTPException(422, str(error)) from None
    return await get_sso(user, request)


@router.delete("/sso", status_code=204)
async def remove_sso(user: Owner, request: Request) -> None:
    async with request.app.state.sessions.begin() as session:
        t = await session.get(Tenant, user.tenant_id)
        t.sso, t.sso_secret = None, None


@router.post("/sso/start", dependencies=[public])
async def start(body: Start, request: Request) -> JSONResponse:
    """Returns where to send the browser. The answer can only be used by the same browser."""
    here = await current_user(request)
    if body.purpose == "connect" and here is None:
        raise HTTPException(401, "Please sign in.")
    async with request.app.state.sessions.begin() as session:
        t = await session.get(Tenant, FIRST)
        if not t.sso:
            raise HTTPException(409, "Company sign-in is not set up.")
        data = {"verifier": secrets.token_urlsafe(48), "nonce": secrets.token_urlsafe(24), "purpose": body.purpose}
        if body.purpose == "invite":
            data["invite"] = str((await take_link(session, body.token, "invite", keep=True)).id)
        link, state = new_link("sso", UNDER_WAY, data=data, user_id=here.id if body.purpose == "connect" else None)
        session.add(link)
    try:
        about = await _discover(t.sso["issuer"])
        async with _client(request, t.sso, t.sso_secret) as client:
            url, _ = client.create_authorization_url(about["authorization_endpoint"], state=state, nonce=data["nonce"],
                                                     code_verifier=data["verifier"])
    except (SsoError, SecretError) as error:
        raise HTTPException(502, str(error)) from None
    response = JSONResponse({"url": url})
    set_cookie(request, response, COOKIE, state, UNDER_WAY)
    return response


async def _claims(request: Request, t: Tenant, code: str, data: dict) -> dict:
    """Exchange the code and check the identity token: signature, issuer, audience, time and nonce."""
    about = await _discover(t.sso["issuer"])
    async with _client(request, t.sso, t.sso_secret) as client:
        try:
            answer = await client.fetch_token(about["token_endpoint"], code=code, code_verifier=data["verifier"],
                                              grant_type="authorization_code")
        except Exception:  # noqa: BLE001 - the text can hold the code or the secret
            raise SsoError("The sign-in service did not accept the request. Check the client ID and secret.") from None
    async with httpx.AsyncClient(timeout=15) as plain:
        keys = await _json(plain, about["jwks_uri"])
    try:
        claims = jwt.decode(answer["id_token"], KeySet.import_key_set(keys), algorithms=ALGORITHMS).claims
        jwt.JWTClaimsRegistry(
            leeway=60, iss={"essential": True, "value": t.sso["issuer"]}, aud={"essential": True, "value": t.sso["client_id"]},
            exp={"essential": True}, sub={"essential": True}, nonce={"essential": True, "value": data["nonce"]}).validate(claims)
        if claims.get("azp", t.sso["client_id"]) != t.sso["client_id"]:
            raise ValueError
    except Exception:  # noqa: BLE001 - whatever is wrong with it, it is not accepted
        raise SsoError("The answer of the sign-in service could not be verified.") from None
    return claims


@router.get("/sso/callback", dependencies=[public])
async def callback(request: Request, state: str = "", code: str = "") -> RedirectResponse:
    def back(page: str) -> RedirectResponse:
        response = RedirectResponse(f"/#/{page}", 303)
        response.delete_cookie(COOKIE, path="/")
        return response

    if not state or not secrets.compare_digest(state.encode(), request.cookies.get(COOKIE, "").encode()):
        return back("sso/other-browser")
    sessions = request.app.state.sessions
    try:
        async with sessions.begin() as session:
            under_way = await take_link(session, state, "sso")
            t = await session.get(Tenant, FIRST)
        if not code or not t.sso:
            return back("sso/cancelled")
        claims = await _claims(request, t, code, under_way.data)
    except HTTPException:
        return back("sso/expired")
    except (SsoError, SecretError):
        return back("sso/failed")
    issuer, subject = claims["iss"], str(claims["sub"])
    async with sessions.begin() as session:
        user = await session.scalar(select(User).where(User.issuer == issuer, User.subject == subject))
        if under_way.data["purpose"] == "connect":
            here = await current_user(request)
            if here is None or here.id != under_way.user_id or (user and user.id != here.id):
                return back("sso/taken")
            me = await session.get(User, here.id)
            me.issuer, me.subject = issuer, subject
            return back("account")
        invite = None
        if under_way.data["purpose"] == "invite":
            invite = await session.scalar(select(Link).where(Link.id == uuid.UUID(under_way.data["invite"])).with_for_update())
        if user is None:
            if invite is None:
                return back("sso/unknown")
            name = str(claims.get("name") or claims.get("preferred_username") or claims.get("email") or "New member")
            tenant = (await session.get(Workspace, invite.workspace_id)).tenant_id
            user = User(id=uuid.uuid4(), tenant_id=tenant, name=name.strip()[:100] or "New member", issuer=issuer, subject=subject)
            session.add(user)
            await session.flush()
        if invite is not None:
            await join(session, invite, user)
            await session.delete(invite)
        response = back(f"w/{invite.workspace_id}" if invite is not None else "")
        await start_session(session, user.id, request, response)
    return response
