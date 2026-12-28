"""OData services, versions 2 to 4: they describe their own data."""
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from urllib.parse import quote
from xml.etree import ElementTree

import httpx

from . import MAX_ROWS, Collection, ConnectProblem, Field, flat
from .rest import MAX_PAGES
from .web import WebReader

TICKS = re.compile(r"/Date\((-?\d+)([+-]\d+)?\)/")


def _plain(row: dict) -> dict:
    """Without links and remarks of the protocol, and with dates written the usual way."""
    out = {}
    for k, v in row.items():
        if k.startswith("__") or "@odata" in k or (isinstance(v, dict) and "__deferred" in v):
            continue
        if isinstance(v, str) and (m := TICKS.fullmatch(v)):
            moment = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=int(m[1]))
            v = moment.date().isoformat() if not moment.time().replace(tzinfo=None).isoformat().strip("0:.") else moment.isoformat()
        out[k] = _plain(v) if isinstance(v, dict) else v
    return out


class ODataConnection(WebReader):
    _sets: dict[str, list[Field]] | None = None
    _old = False

    async def _known(self) -> dict[str, list[Field]]:
        if self._sets is None:
            async with self._client() as client:
                text = (await self._fetch(client, f"{self.url}/$metadata", accept="application/xml")).content
            try:
                if b"<!DOCTYPE" in text[:5000] or b"<!ENTITY" in text:
                    raise ElementTree.ParseError
                root = ElementTree.fromstring(text)
            except ElementTree.ParseError:
                raise ConnectProblem(f"{self.name} does not describe its data as an OData service does. Check the address.") from None
            self._old = not root.get("Version", "").startswith("4")
            types, bases = {}, {}
            for schema in root.iter():
                if schema.tag.rpartition("}")[2] != "Schema":
                    continue
                space = schema.get("Namespace", "")
                for entity in schema:
                    if entity.tag.rpartition("}")[2] != "EntityType":
                        continue
                    links, fields = {}, []
                    for part in entity.iter():
                        if part.tag.rpartition("}")[2] == "NavigationProperty":
                            for c in part:
                                if c.tag.rpartition("}")[2] == "ReferentialConstraint" and c.get("Property"):
                                    links[c.get("Property")] = part.get("Type", "").rpartition(".")[2]
                    for part in entity:
                        kind = part.get("Type", "").removeprefix("Edm.").lower()
                        if part.tag.rpartition("}")[2] == "Property" and kind not in ("binary", "stream"):
                            label = next((v for k, v in part.attrib.items() if k.endswith("}label")), "")
                            fields.append(Field(name=part.get("Name", ""), label=label, type=kind, links_to=links.get(part.get("Name"), "")))
                    types[f"{space}.{entity.get('Name')}"], bases[f"{space}.{entity.get('Name')}"] = fields, entity.get("BaseType")
                    if schema.get("Alias"):
                        types[f"{schema.get('Alias')}.{entity.get('Name')}"] = fields

            def everything(kind: str, depth: int = 0) -> list[Field]:
                inherited = everything(bases[kind], depth + 1) if bases.get(kind) and depth < 10 else []
                return inherited + types.get(kind, [])
            self._sets = {x.get("Name", ""): everything(x.get("EntityType", "")) for x in root.iter()
                          if x.tag.rpartition("}")[2] == "EntitySet"}
        return self._sets

    async def _need(self, collection: str) -> list[Field]:
        known = await self._known()
        if collection not in known:
            raise ConnectProblem(f"{self.name} has nothing called {collection}.")
        return known[collection]

    async def collections(self) -> list[Collection]:
        return [Collection(id=k) for k in await self._known()]

    async def count(self, collection: str) -> int | None:
        await self._need(collection)
        async with self._client() as client:
            text = (await self._fetch(client, f"{self.url}/{quote(collection)}/$count", accept="text/plain")).text
        return int(n) if (n := text.strip("\ufeff \r\n")).isdigit() else None

    async def fields(self, collection: str) -> list[Field]:
        return await self._need(collection)

    async def rows(self, collection: str, fields: list[str] | None = None, limit: int = MAX_ROWS) -> list[dict]:
        known = [f.name for f in await self._need(collection)]
        wanted = [f for f in dict.fromkeys(x.split(".")[0] for x in fields or known) if f in known]
        ask = {"$select": ",".join(wanted)} if wanted else {}
        ask |= {"$top": str(limit)} if limit < MAX_ROWS else {}
        ask |= {"$format": "json"} if self._old else {}
        url, rows = str(httpx.URL(f"{self.url}/{quote(collection)}", params=ask)), []
        async with self._client() as client:
            for _ in range(MAX_PAGES):
                content = await self._get(client, url)
                inner = content.get("d", content) if isinstance(content, dict) else None
                found = inner if isinstance(inner, list) else inner.get("results", inner.get("value")) if isinstance(inner, dict) else None
                if not isinstance(found, list):
                    raise ConnectProblem(f"{self.name} did not answer with a list for {collection}.")
                rows += [flat(_plain(r)) for r in found if isinstance(r, dict)]
                following = None if isinstance(inner, list) else inner.get("__next") or inner.get("@odata.nextLink")
                if not following or len(rows) >= limit:
                    return rows[:limit]
                url = str(httpx.URL(url).join(following))
        raise ConnectProblem(f"{self.name} holds more records than can be read at once.")
