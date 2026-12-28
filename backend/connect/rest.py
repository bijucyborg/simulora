"""Web APIs: those that publish an OpenAPI description, or a list of paths. Only GET, and only on the address that was connected."""
from __future__ import annotations

import re
from datetime import date, timedelta
from urllib.parse import urljoin, urlsplit

import httpx
from pydantic import SecretStr

from . import MAX_ROWS, Collection, ConnectProblem, Field, flat, seen_fields
from .web import SignIn, WebReader

MAX_PAGES = 500
LISTS = ("data", "items", "results", "value", "records", "content", "entries", "rows")
TOTALS = ("total", "total_count", "totalCount", "totalResults", "totalElements", "count")
NEXT = ("next", "next_page_url", "nextPage", "nextLink", "@odata.nextLink")


def _dig(content: object, *names: str) -> object:
    """The first of these found at the top, or inside a part such as links or meta."""
    if isinstance(content, dict):
        for inner in (content, *(content[k] for k in ("links", "_links", "meta", "paging", "pagination", "page") if isinstance(content.get(k), dict))):
            for n in names:
                if inner.get(n) not in (None, ""):
                    return inner[n]
    return None


class RestConnection(WebReader):
    def __init__(self, name: str, url: str, secret: SecretStr, sign_in: SignIn | None = None, description: str = "",
                 paths: dict[str, str] | None = None):
        super().__init__(name, url, secret, sign_in)
        self.description, self._paths = description or "openapi.json", dict(paths) if paths else None

    async def _known(self) -> dict[str, str]:
        if self._paths is None:
            async with self._client() as client:
                about = await self._get(client, urljoin(self.url + "/", self.description))
            if not isinstance(about, dict) or not isinstance(about.get("paths"), dict):
                raise ConnectProblem(f"{self.name} has no OpenAPI description at this address. List the paths to read instead.")
            own = urlsplit(self.url).path
            servers = [urljoin(self.url + "/", str(s.get("url", ""))) for s in about.get("servers") or [] if isinstance(s, dict)]
            base = next((urlsplit(s).path.rstrip("/") for s in servers if urlsplit(s)[:2] == urlsplit(self.url)[:2]), "")
            self._paths = {}
            for path, verbs in about["paths"].items():
                spec = verbs.get("get") if isinstance(verbs, dict) else None
                whole = base + path if base and not path.startswith(base + "/") else path
                if spec is None or "{" in path or not whole.startswith(own + "/"):
                    continue
                if any(p.get("required") and p.get("in") == "query" for p in spec.get("parameters") or [] if isinstance(p, dict)):
                    continue
                self._paths[whole] = str(spec.get("summary") or spec.get("description") or "")[:200]
        return self._paths

    async def collections(self) -> list[Collection]:
        return [Collection(id=k, label=v) for k, v in (await self._known()).items()]

    async def count(self, collection: str) -> None:
        return None

    async def fields(self, collection: str) -> list[Field]:
        return seen_fields(await self.rows(collection, limit=200))

    def _address(self, collection: str) -> str:
        today = date.today()
        path = collection.replace("{from}", str(today - timedelta(7))).replace("{to}", str(today + timedelta(90)))
        origin = "{}://{}".format(*urlsplit(self.url)[:2])
        own = urlsplit(self.url).path
        return origin + path if path.startswith(own + "/") else f"{self.url}/{path.lstrip('/')}"

    async def rows(self, collection: str, fields: list[str] | None = None, limit: int = MAX_ROWS) -> list[dict]:
        if collection not in await self._known():
            raise ConnectProblem(f"{self.name} has nothing called {collection}.")
        url, rows, seen = self._address(collection), [], set()
        async with self._client() as client:
            for _ in range(MAX_PAGES):
                seen.add(url)
                r = await self._fetch(client, url)
                try:
                    content = r.json()
                except ValueError:
                    raise ConnectProblem(f"{self.name} did not answer with data.") from None
                found = content if isinstance(content, list) else next(
                    (content[k] for k in LISTS if isinstance(content.get(k), list)), None) if isinstance(content, dict) else None
                if found is None:
                    raise ConnectProblem(f"{self.name} did not answer with a list for {collection}.")
                rows += [flat(x) for x in found if isinstance(x, dict)]
                if len(rows) >= limit:
                    return rows[:limit]
                if m := re.search(r'<([^>]+)>\s*;[^,]*rel="?next"?', r.headers.get("link", "")):
                    following = m[1]
                else:
                    following = _dig(content, *NEXT)
                    following = following.get("href") if isinstance(following, dict) else following
                if not following or not isinstance(following, str):
                    total = _dig(content, *TOTALS)
                    if isinstance(total, int) and not isinstance(total, bool) and total > len(rows):
                        raise ConnectProblem(f"{self.name} gave only {len(rows)} of {total} records for {collection}. Its way of "
                                             "dividing data into pages is not supported yet.")
                    return rows
                try:
                    url = str(httpx.URL(url).join(following))
                except httpx.InvalidURL:
                    raise ConnectProblem(f"{self.name} did not answer with a usable next page.") from None
                if url in seen:
                    return rows
        raise ConnectProblem(f"{self.name} holds more records than can be read at once.")
