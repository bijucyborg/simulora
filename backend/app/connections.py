"""Reading connected systems and uploaded files in one way, what may be read, and plans made from data that was matched."""
from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, date, datetime
from pathlib import PurePath
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError
from sqlalchemy import delete, func, select

from agent import provenance
from connect import Collection, Connection, ConnectProblem
from connect.choose import Limited, suggested
from connect.documents import extract_document, is_document_name
from connect.explain import explain, title
from connect.files import FileConnection
from connect.odata import ODataConnection
from connect.package import PackageConnection
from connect.rest import RestConnection
from connect.shape import Match, ShapeProblem, shape
from connect.sql import PostgresConnection, SqlServerConnection
from data.sources import KINDS, Settings
from model.build import PlanSettings, Unclear, work_plan
from model.tables import TABLES, Cleaned, clean
from packs.shift_planning.convert import SHOWN_IN, from_problem

from .access import IN_WORKSPACE, Access, Connector, Planner, Uploader, Viewer
from .models import DataSet, Upload
from .models import System as Stored
from .packs import PACKS
from .scenarios import ScenarioError, checked
from .secrets import SecretError, decrypt, encrypt

router = APIRouter(prefix=IN_WORKSPACE)
PACK = "shift_planning"  # the only planner so far that is made of building blocks
MAX_FILE = 20_000_000


def connect(name: str, kind: str, x: Settings, secret: SecretStr) -> Connection:
    if kind == "odoo":
        return PackageConnection(name, "odoo", {"url": x.url, "database": x.database, "username": x.username}, secret)
    if kind == "rest":
        return RestConnection(name, x.url, secret, x.sign_in, x.description, {p: "" for p in x.paths})
    if kind in ("rest_workforce", "rest_tms"):
        return RestConnection(name, x.url, secret, paths={v.path: k for k, v in (KINDS[kind].mapping | x.mapping).items()})
    if kind == "odata":
        return ODataConnection(name, x.url, secret, x.sign_in)
    database = {"postgres": PostgresConnection, "sqlserver": SqlServerConnection}[kind]
    return database(name, x.host, x.port, x.database, x.username, secret, x.tls)


async def _open(at: Access, row: Stored) -> Connection:
    """Everything the account can reach. Only for choosing what may be read; the assistant gets `limited`."""
    if row.kind == "file":
        async with at.sessions() as session:
            content = await session.scalar(select(Upload.content).where(Upload.system_id == row.id))
        return await asyncio.to_thread(FileConnection, row.name, content or b"")
    try:
        return connect(row.name, row.kind, Settings.model_validate(row.settings), decrypt(at.settings, row.secret))
    except SecretError as error:
        raise ConnectProblem(str(error)) from None


def may_explore(row: Stored) -> bool:
    return row.kind in ("file", "rest_workforce", "rest_tms") or bool(row.readable) or bool(row.settings.get("paths"))


async def limited(at: Access, row: Stored) -> Connection:
    """Only what somebody chose. A file was uploaded for this purpose, and listed paths were chosen one by one."""
    inner = await _open(at, row)
    if row.readable is None and may_explore(row):
        return inner
    return Limited(inner, [c["id"] for c in row.readable or []])


async def try_out(connection: Connection) -> str:
    """A list alone proves little: some systems show it to anybody. So a record is read as well."""
    found = await connection.collections()
    if not found:
        raise ConnectProblem(f"{connection.name} answers, but shows nothing that can be read. The user may lack rights.")
    problem = None
    for c in sorted(found, key=lambda c: not suggested(c))[:3]:
        try:
            await connection.rows(c.id, limit=1)
            return f"It works. Found {len(found)} kind{'' if len(found) == 1 else 's'} of records."
        except ConnectProblem as error:
            problem = problem or error
    raise problem


class Reader:
    """Reads for one turn or one plan, with the rights of one person, and nothing twice."""

    def __init__(self, at: Access):
        self.at, self.rows_, self.open = at, {}, {}

    async def system(self, system_id: str) -> Stored:
        try:
            wanted = uuid.UUID(system_id)
        except ValueError:
            raise ConnectProblem("That is not the id of a connected system.") from None
        async with self.at.sessions() as session:
            row = await self.at.find(session, Stored, wanted)
        if row is None:
            raise ConnectProblem("This system or file is no longer connected.")
        return row

    async def connection(self, system_id: str) -> Connection:
        if system_id not in self.open:
            self.open[system_id] = await limited(self.at, await self.system(system_id))
        return self.open[system_id]

    async def _raw(self, m: Match) -> dict[str, list[dict]]:
        needed, sources = m.needed(), [m.source, *m.joins]
        if len(needed) != len(sources):
            raise ShapeProblem("Every source needs its own alias.")

        async def one(s):
            key = (s.connection, s.collection, tuple(sorted(needed[s.alias])))
            if key not in self.rows_:
                self.rows_[key] = await (await self.connection(s.connection)).rows(s.collection, needed[s.alias] or None)
            return self.rows_[key]
        return dict(zip((s.alias for s in sources), await asyncio.gather(*map(one, sources)), strict=True))

    async def table(self, name: str, matches: list[Match], typed: list[dict]) -> Cleaned:
        rows = []
        for m in matches:
            rows += await asyncio.to_thread(shape, m, await self._raw(m))
        rows += typed
        columns = {k: None for r in rows for k in r}
        return clean(name, [columns | r for r in rows])

    async def names(self, matches: list[Match]) -> dict[str, str]:
        ids = dict.fromkeys(s.connection for m in matches for s in (m.source, *m.joins))
        return {i: (await self.system(i)).name for i in ids}


class Request_(PlanSettings):
    """Everything needed to make the same scenario again with today's data."""
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=150)
    matches: dict[str, list[Match]]
    typed: dict[str, list[dict]] = Field(default_factory=dict, description="What the user said, by table")
    time_zone: str = "UTC"


def _said(rows: list[dict]) -> str:
    return "; ".join(", ".join(f"{k.replace('_', ' ')} {f'{v:g}' if isinstance(v, float) else v}" for k, v in r.items() if v is not None) for r in rows[:6]) + (
        f"; and {len(rows) - 6} more" if len(rows) > 6 else "")


async def steps(reader: Reader, matches: dict[str, list[Match]], typed: dict[str, list[dict]]) -> list[str]:
    names = await reader.names([m for ms in matches.values() for m in ms])
    out = []
    for t in TABLES:  # in a sensible order, however they were stored
        out += [explain(m, names) for m in matches.get(t, [])]
        if typed.get(t):
            out.append(f"{title(t)}: from the chat: {_said(typed[t])}.")
    return out


async def gather_matched(at: Access, wish: Request_, reader: Reader | None = None) -> tuple[dict, dict]:
    """Read everything again and build a scenario. Returns its data and where they came from."""
    reader = reader or Reader(at)
    try:
        zone = ZoneInfo(wish.time_zone)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise ScenarioError("Unknown time zone. Use a name such as Europe/Vienna.") from None
    tables, notes = {}, []
    try:
        for t in dict.fromkeys([*wish.matches, *wish.typed]):
            got = await reader.table(t, wish.matches.get(t, []), wish.typed.get(t, []))
            if got.problems:
                raise ScenarioError(" ".join(got.problems + got.left_out))
            tables[t] = got.rows
            notes += got.left_out
        settings = PlanSettings.model_validate(wish.model_dump(include=set(PlanSettings.model_fields)))
        problem, more = await asyncio.to_thread(work_plan, tables, settings, zone)
        names = await reader.names([m for ms in wish.matches.values() for m in ms])
        how = await steps(reader, wish.matches, wish.typed)
    except (ConnectProblem, ShapeProblem) as error:
        raise ScenarioError(str(error)) from None
    except Unclear as error:
        raise ScenarioError("Not possible yet: " + " ".join(error.problems)) from None
    return checked(PACK, from_problem(problem, wish.name)), {
        "systems": list(names.values()), "read_at": datetime.now(UTC).isoformat(), "notes": notes + more, "steps": how,
        "request": wish.model_dump(mode="json")}


def filled_in(data: dict, wish: Request_, texts: list[str]) -> list[str]:
    """What nobody gave: values that are neither from a system nor in the user's own words."""
    p = PACKS[PACK]
    scenario = p.scenario.model_validate(data)
    read = {SHOWN_IN[t] for t, m in wish.matches.items() if m and not wish.typed.get(t) and t in SHOWN_IN}
    names = {key: name.split(":")[0] for key, name, _ in provenance.entries(p.assumptions(scenario))}
    return [k for k in provenance.assumed(p.assumptions, scenario, texts) if names[k] not in read]


async def remember(session, at: Access, wish: Request_) -> None:
    """Keep a confirmed match for the next plan. The same name or the same steps replace the old one."""
    new = wish.model_dump(mode="json")
    rows = list(await session.scalars(select(DataSet).where(DataSet.workspace_id == at.workspace_id)))
    old = next((r for r in rows if r.name == wish.name or r.request["matches"] == new["matches"]), None)
    if old:
        old.request, old.used_at = new, func.now()
    else:
        session.add(DataSet(id=uuid.uuid4(), workspace_id=at.workspace_id, name=wish.name, request=new))


async def data_sets(session, at: Access) -> list[DataSet]:
    return list(await session.scalars(select(DataSet).where(DataSet.workspace_id == at.workspace_id)
                                      .order_by(DataSet.used_at.desc()).limit(50)))


def saved_wish(row: DataSet, first_day: date, days: int | None, time_zone: str) -> Request_:
    try:
        return Request_.model_validate(row.request | {
            "first_day": first_day, "days": days or row.request["days"], "time_zone": time_zone})
    except ValidationError:
        raise ScenarioError("This saved data can no longer be used. Match it again.") from None


# --- What may be read

class Choice(BaseModel):
    collections: list[str] = Field(max_length=2000)


async def _row(at: Access, system_id: uuid.UUID) -> Stored:
    async with at.sessions() as session:
        row = await at.find(session, Stored, system_id)
    if row is None:
        raise HTTPException(404, "This system is no longer connected.")
    return row


async def _everything(at: Access, row: Stored) -> list[Collection]:
    try:
        return await (await _open(at, row)).collections()
    except ConnectProblem as error:
        raise HTTPException(422, str(error)) from None


@router.get("/systems/{system_id}/collections")
async def list_collections(system_id: uuid.UUID, at: Connector) -> list[dict]:
    """All the system shows to this account, what is chosen, and before the first choice a suggestion."""
    row = await _row(at, system_id)
    chosen = None if row.readable is None else {c["id"] for c in row.readable}
    return [{**c.model_dump(), "chosen": suggested(c) if chosen is None else c.id in chosen} for c in await _everything(at, row)]


@router.put("/systems/{system_id}/readable")
async def choose(system_id: uuid.UUID, body: Choice, at: Connector) -> dict:
    row = await _row(at, system_id)
    known = {c.id: c for c in await _everything(at, row)}
    if unknown := [c for c in body.collections if c not in known]:
        raise HTTPException(422, f"{row.name} has nothing called {unknown[0][:100]}.")
    async with at.sessions.begin() as session:
        row = await session.merge(row)
        row.readable = [known[c].model_dump() for c in dict.fromkeys(body.collections)]
        at.note(session, f"allowed {len(row.readable)} kinds of records to be read from {row.name}")
    return {"chosen": len(row.readable)}


# --- Files

@router.post("/files", status_code=201)
async def upload(request: Request, at: Uploader, name: str = Query(min_length=1, max_length=300)) -> dict:
    """The body is the file (spreadsheet, CSV, PDF, Word, or Markdown). Same name replaces the old one."""
    clean_name = "".join(c for c in PurePath(name.replace("\\", "/")).name if c.isprintable())[-100:].strip()
    lower = clean_name.lower()
    if not lower.endswith((".xlsx", ".xlsm", ".csv", ".tsv", ".txt", ".pdf", ".docx", ".md")):
        raise HTTPException(422, "Choose an Excel, CSV, PDF, Word (.docx), Markdown, or text file.")
    content = bytearray()
    async for part in request.stream():
        content += part
        if len(content) > MAX_FILE:
            raise HTTPException(413, "This file is larger than 20 MB.")
    raw = bytes(content)
    try:
        kind = "document" if is_document_name(clean_name) else "file"
        sheets: list[str] = []
        pages = 0
        if kind == "file":
            try:
                found = await (await asyncio.to_thread(FileConnection, clean_name, raw)).collections()
                if not found:
                    raise ConnectProblem(f"{clean_name} holds no rows.")
                sheets = [c.id for c in found]
            except ConnectProblem:
                if lower.endswith(".txt"):
                    kind = "document"
                else:
                    raise
        if kind == "document":
            doc = await asyncio.to_thread(extract_document, clean_name, raw)
            pages = len(doc.pages)
        async with at.sessions.begin() as session:
            row = await session.scalar(select(Stored).where(
                Stored.workspace_id == at.workspace_id, Stored.kind.in_(("file", "document")), Stored.name == clean_name))
            replaced = row is not None
            if row is None:
                row = Stored(id=uuid.uuid4(), workspace_id=at.workspace_id, name=clean_name, kind=kind,
                             settings=Settings().model_dump(), secret=encrypt(at.settings, SecretStr("")))
                session.add(row)
                await session.flush()
            else:
                row.kind = kind
            await session.merge(Upload(system_id=row.id, workspace_id=at.workspace_id, content=raw))
            at.note(session, f"{'replaced' if replaced else 'uploaded'} {clean_name}")
            out: dict = {"id": row.id, "name": row.name, "kind": kind, "replaced": replaced}
            if sheets:
                out["sheets"] = sheets
            if pages:
                out["pages"] = pages
            return out
    except ConnectProblem as error:
        raise HTTPException(422, str(error)) from None
    except SecretError as error:
        raise HTTPException(409, str(error)) from None


@router.delete("/files/{system_id}", status_code=204)
async def remove_file(system_id: uuid.UUID, at: Uploader) -> None:
    row = await _row(at, system_id)
    if row.kind not in ("file", "document"):
        raise HTTPException(404, "There is no such file.")
    async with at.sessions.begin() as session:
        await session.execute(delete(Stored).where(Stored.id == row.id, Stored.workspace_id == at.workspace_id))
        at.note(session, f"removed the file {row.name}")


# --- Matched data that is used again

@router.get("/data-sets")
async def list_data_sets(at: Viewer) -> list[dict]:
    reader, out = Reader(at), []
    async with at.sessions() as session:
        rows = await data_sets(session, at)
    for r in rows:
        try:
            wish = Request_.model_validate(r.request)
            how, works = await steps(reader, wish.matches, wish.typed), True
        except (ConnectProblem, ValidationError):
            how, works = ["A system or file it needs is no longer connected."], False
        out.append({"id": r.id, "name": r.name, "steps": how, "works": works, "used_at": r.used_at})
    return out


@router.delete("/data-sets/{data_set_id}", status_code=204)
async def forget_data_set(data_set_id: uuid.UUID, at: Planner) -> None:
    async with at.sessions.begin() as session:
        row = await at.find(session, DataSet, data_set_id)
        if row is None:
            raise HTTPException(404, "There is no such saved data.")
        at.note(session, f"forgot how to find the data for {row.name}")
        await session.delete(row)

