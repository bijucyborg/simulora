"""Web APIs that publish an OpenAPI description. Only GET is used, and only on the address that was connected."""
from __future__ import annotations

import json
from urllib.parse import urljoin, urlsplit

import httpx
from pydantic import SecretStr

from . import MAX_ROWS, Collection, ConnectProblem, Field, flat, seen_fields

MAX_PAGES, MAX_BYTES = 500, 50_000_000
LISTS = ("data", "items", "results", "value", "records")


class RestConnection:
    def __init__(self, name: str, url: str, key: SecretStr, description: str = "openapi.json"):
        self.name, self.url, self.key, self.description = name, url.rstrip("/"), key, description
        self._paths: dict[str, str] | None = None

    async def _get(self, client: httpx.AsyncClient, url: str) -> object:
        if urlsplit(url)[:2] != urlsplit(self.url)[:2]:  # the key must not leave for another address
            raise ConnectProblem(f"{self.name} points to another address, which is not followed.")
        try:
            r = await client.get(url, headers={"Authorization": f"Bearer {self.key.get_secret_value()}"})
        except (httpx.HTTPError, httpx.InvalidURL):
            raise ConnectProblem(f"{self.name} did not answer.") from None
        if r.status_code in (401, 403):
            raise ConnectProblem(f"{self.name} refused the sign-in for this data.")
        if r.status_code != 200 or len(r.content) > MAX_BYTES:
            raise ConnectProblem(f"{self.name} did not return this data (answer {r.status_code}).")
        try:
            return r.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ConnectProblem(f"{self.name} did not answer with data.") from None

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=30, follow_redirects=False)

    async def _known(self) -> dict[str, str]:
        if self._paths is None:
            async with self._client() as client:
                about = await self._get(client, urljoin(self.url + "/", self.description))
            own = urlsplit(self.url).path
            self._paths = {}
            for path, verbs in (about.get("paths") or {}).items() if isinstance(about, dict) else ():
                spec = verbs.get("get")
                if spec is not None and "{" not in path and path.startswith(own + "/"):
                    self._paths[path] = spec.get("summary") or spec.get("description") or ""
        return self._paths

    async def collections(self) -> list[Collection]:
        return [Collection(id=k, label=v) for k, v in (await self._known()).items()]

    async def count(self, collection: str) -> None:
        return None

    async def fields(self, collection: str) -> list[Field]:
        return seen_fields(await self.rows(collection, limit=200))

    async def rows(self, collection: str, fields: list[str] | None = None, limit: int = MAX_ROWS) -> list[dict]:
        if collection not in await self._known():
            raise ConnectProblem(f"{self.name} has nothing called {collection}.")
        url = urljoin(self.url, collection)
        rows: list = []
        async with self._client() as client:
            for _ in range(MAX_PAGES):
                content = await self._get(client, url)
                found = content if isinstance(content, list) else next(
                    (content[k] for k in LISTS if isinstance(content.get(k), list)), None)
                if found is None:
                    raise ConnectProblem(f"{self.name} did not answer with a list for {collection}.")
                rows += [flat(r) for r in found if isinstance(r, dict)]
                following = content.get("next") if isinstance(content, dict) else None
                if not following or len(rows) >= limit:
                    return rows[:limit]
                url = urljoin(url, str(following))
        raise ConnectProblem(f"{self.name} holds more records than can be read at once.")
