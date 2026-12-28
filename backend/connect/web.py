"""What web services have in common: signing in, staying on one address, and never passing on what the other side said."""
from __future__ import annotations

import json
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, SecretStr

from . import ConnectProblem
from .net import web_client

MAX_BYTES = 50_000_000


class SignIn(BaseModel):
    how: Literal["bearer", "header", "basic", "oauth", "none"] = "bearer"
    username: str = ""  # or the client id
    header: str = ""
    token_url: str = ""
    scope: str = ""


class WebReader:
    def __init__(self, name: str, url: str, secret: SecretStr, sign_in: SignIn | None = None):
        self.name, self.url, self.secret, self.sign_in = name, url.rstrip("/"), secret, sign_in or SignIn()
        self._token = ""

    def _client(self) -> httpx.AsyncClient:
        return web_client()

    async def _headers(self, client: httpx.AsyncClient) -> dict:
        secret, s = self.secret.get_secret_value(), self.sign_in
        if s.how == "none":
            return {}
        if s.how == "header":
            return {s.header: secret}
        if s.how == "basic":
            return {"Authorization": httpx.BasicAuth(s.username, secret)._auth_header}
        if s.how == "oauth" and not self._token:
            form = {"grant_type": "client_credentials", "client_id": s.username, "client_secret": secret}
            try:
                r = await client.post(s.token_url, data=form | ({"scope": s.scope} if s.scope else {}))
                self._token = str(r.json()["access_token"])
            except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, TypeError):
                raise ConnectProblem(f"{self.name} refused the sign-in. Check the client id, the secret and the sign-in address.") from None
        return {"Authorization": f"Bearer {self._token if s.how == 'oauth' else secret}"}

    async def _fetch(self, client: httpx.AsyncClient, url: str, accept: str = "application/json") -> httpx.Response:
        if urlsplit(url)[:2] != urlsplit(self.url)[:2]:  # the key must not leave for another address
            raise ConnectProblem(f"{self.name} points to another address, which is not followed.")
        try:
            headers = {"Accept": accept, **await self._headers(client)}
            async with client.stream("GET", url, headers=headers) as r:
                if r.status_code in (401, 403):
                    raise ConnectProblem(f"{self.name} refused the sign-in for this data.")
                if r.status_code != 200:
                    raise ConnectProblem(f"{self.name} did not return this data (answer {r.status_code}).")
                got = bytearray()
                async for part in r.aiter_bytes():
                    got += part
                    if len(got) > MAX_BYTES:
                        raise ConnectProblem(f"{self.name} sent more than can be read at once.")
                return httpx.Response(200, headers={k: v for k, v in r.headers.items() if k in ("content-type", "link")}, content=bytes(got),
                                      request=r.request)
        except (httpx.HTTPError, httpx.InvalidURL, UnicodeError):
            raise ConnectProblem(f"{self.name} did not answer. Check the address and that the system is running.") from None

    async def _get(self, client: httpx.AsyncClient, url: str) -> object:
        try:
            return (await self._fetch(client, url)).json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ConnectProblem(f"{self.name} did not answer with data.") from None
