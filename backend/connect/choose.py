"""What the assistant may see of a connection. An Integrator decides; this only suggests, by common words."""
from __future__ import annotations

import re

from . import MAX_ROWS, Collection, Connection, ConnectProblem, Field

USEFUL = re.compile(r"order|deliver|shipment|stock|inventor|product|item|article|material|component|bill|bom|recipe|routing|operation|"
                    r"work ?cent|work ?area|station|machine|equipment|shift|absence|leave|holiday|employ|staff|skill|qualif|job|task|"
                    r"auftr|liefer|lager|artikel|teile|arbeits|schicht|urlaub|mitarbeit", re.IGNORECASE)
PRIVATE = re.compile(r"payroll|salar|applicant|candidate|apprais|medical|health|bank|payment|invoice|account|journal|tax|password|token|"
                     r"secret|credential|session|user|login|permission|message|mail|chat|note|attach|log\b|histor|audit|setting|config|"
                     r"wizard|report|gehalt|lohn|bewerb|konto|rechnung", re.IGNORECASE)


def suggested(c: Collection) -> bool:
    text = f"{c.id} {c.label}"
    return bool(USEFUL.search(text)) and not PRIVATE.search(text)


class Limited:
    """A connection of which only chosen collections exist."""

    def __init__(self, inner: Connection, allowed: list[str]):
        self.inner, self.name, self.allowed = inner, inner.name, set(allowed)

    def _check(self, collection: str) -> None:
        if collection not in self.allowed:
            raise ConnectProblem(f"{self.name} has nothing called {collection} that may be read here.")

    async def collections(self) -> list[Collection]:
        return [c for c in await self.inner.collections() if c.id in self.allowed]

    async def count(self, collection: str) -> int | None:
        self._check(collection)
        return await self.inner.count(collection)

    async def fields(self, collection: str) -> list[Field]:
        self._check(collection)
        return await self.inner.fields(collection)

    async def rows(self, collection: str, fields: list[str] | None = None, limit: int = MAX_ROWS) -> list[dict]:
        self._check(collection)
        return await self.inner.rows(collection, fields, limit)
