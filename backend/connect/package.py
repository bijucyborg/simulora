"""Systems reached through the connector service, which describes them in the same terms."""
from __future__ import annotations

import os

import httpx
from pydantic import SecretStr

from . import MAX_ROWS, Collection, ConnectProblem, Field, flat

PROBLEMS = {
    "unreachable": "{name} did not answer. Check the address and that the system is running.",
    "sign_in": "{name} refused the sign-in. Check the user name, the password or key, and the database name.",
    "too_much": "{name} holds more records than can be read at once.",
}


class PackageConnection:
    def __init__(self, name: str, connector: str, settings: dict, secret: SecretStr):
        self.name, self.connector, self.settings, self.secret = name, connector, settings, secret

    async def _ask(self, action: str, **what):
        url = os.environ.get("CONNECTOR_URL", "http://127.0.0.1:8100")
        try:
            async with httpx.AsyncClient(timeout=90) as client:
                r = await client.post(f"{url}/{action}", json={
                    "connector": self.connector, **what,
                    "settings": self.settings | {"password": self.secret.get_secret_value()}})
            content = r.json()
        except (httpx.HTTPError, ValueError):
            raise ConnectProblem("The connector service is not running.") from None
        if r.status_code != 200:
            raise ConnectProblem(PROBLEMS.get(content.get("problem"), "{name} could not read this.").format(name=self.name))
        return content["result"]

    async def collections(self) -> list[Collection]:
        return [Collection(**x) for x in await self._ask("collections")]

    async def count(self, collection: str) -> int:
        return await self._ask("count", collection=collection)

    async def fields(self, collection: str) -> list[Field]:
        return [Field(**x) for x in await self._ask("fields", collection=collection)]

    async def rows(self, collection: str, fields: list[str] | None = None, limit: int = MAX_ROWS) -> list[dict]:
        top = sorted({f.split(".")[0] for f in fields}) if fields else None
        return [flat(r) for r in await self._ask("rows", collection=collection, fields=top, limit=limit)]
