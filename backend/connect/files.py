"""Excel and CSV files. Every sheet is a collection; its first filled row holds the column names."""
from __future__ import annotations

import csv
import io
import zipfile
from datetime import date, datetime, time

from . import MAX_ROWS, Collection, ConnectProblem, Field, seen_fields

MAX_UNPACKED = 100_000_000  # a small file can unpack to an enormous one


def _plain(value: object) -> object:
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == time() else value.isoformat()
    if isinstance(value, date | time):
        return value.isoformat()
    return value.strip() or None if isinstance(value, str) else value


def _table(lines) -> list[dict]:
    lines = [r for r in ([_plain(v) for v in line] for line in lines) if any(v is not None for v in r)]
    if not lines:
        return []
    names, taken = [], set()
    for i, v in enumerate(lines[0]):
        name = str(v) if v is not None else f"Column {i + 1}"
        while name in taken:
            name += "'"
        taken.add(name)
        names.append(name)
    return [dict(zip(names, r, strict=False)) for r in lines[1:MAX_ROWS + 1]]


class FileConnection:
    def __init__(self, name: str, content: bytes):
        self.name = name
        try:
            if name.lower().endswith((".xlsx", ".xlsm")):
                from openpyxl import load_workbook

                if sum(x.file_size for x in zipfile.ZipFile(io.BytesIO(content)).infolist()) > MAX_UNPACKED:
                    raise ValueError
                book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
                self.sheets = {s.title: _table(s.iter_rows(values_only=True)) for s in book.worksheets}
            else:
                try:
                    text = content.decode("utf-8-sig")
                except UnicodeDecodeError:
                    text = content.decode("cp1252")  # what Excel writes on Windows
                dialect = csv.Sniffer().sniff(text[:5000], ",;\t|")
                self.sheets = {name: _table(csv.reader(io.StringIO(text), dialect))}
        except Exception:  # noqa: BLE001 - many kinds of damage, one message
            raise ConnectProblem(f"{name} could not be read. Save it as an Excel workbook or a CSV file.") from None

    async def collections(self) -> list[Collection]:
        return [Collection(id=k) for k, rows in self.sheets.items() if rows]

    async def count(self, collection: str) -> int:
        return len(self._sheet(collection))

    def _sheet(self, collection: str) -> list[dict]:
        if collection not in self.sheets:
            raise ConnectProblem(f"{self.name} has no sheet called {collection}.")
        return self.sheets[collection]

    async def fields(self, collection: str) -> list[Field]:
        return seen_fields(self._sheet(collection)[:200])

    async def rows(self, collection: str, fields: list[str] | None = None, limit: int = MAX_ROWS) -> list[dict]:
        return self._sheet(collection)[:limit]
