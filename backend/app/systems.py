"""Connected business systems: storing them, trying them out, and planning with what they hold."""
from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select

from connect import ConnectProblem
from data import DataProblem
from data.convert import load_plan, shift_plan
from data.sources import KINDS, ODOO_LOAD, ODOO_SHIFT, Settings, System, read

from . import jobs
from .access import IN_WORKSPACE, Access, Connector, Planner, Right, Viewer
from .connections import Request_, connect, gather_matched, may_explore, try_out
from .models import Conversation, SavedScenario
from .models import System as Stored
from .scenarios import ScenarioError, checked, new_run
from .secrets import SecretError, decrypt, encrypt

router = APIRouter(prefix=IN_WORKSPACE)
# planner: the second system it needs, what to read from the ERP, the translation, and the usual number of days
RECIPES = {"shift_planning": ("workforce", ODOO_SHIFT, shift_plan, 5),
           "load_planning": ("transport", ODOO_LOAD, load_plan, 14)}
MAX_DAYS = 28
NAMES = {"username": "user name or client id", "url": "address", "host": "server", "header": "name of the header",
         "token_url": "sign-in address"}
SIGN_IN_NEEDS = {"basic": ["username"], "header": ["header"], "oauth": ["username", "token_url"]}


class SystemInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: str
    settings: Settings
    secret: SecretStr | None = Field(default=None, description="Password or key. Leave out to keep the stored one")
    id: uuid.UUID | None = Field(default=None, description="When testing changes to a stored system")


class PlanRequest(BaseModel):
    pack: str
    erp_id: uuid.UUID
    other_id: uuid.UUID
    start: date | None = Field(default=None, description="First day; next Monday if left out")
    days: int | None = Field(default=None, ge=1, le=MAX_DAYS)
    time_zone: str = Field(default="UTC", max_length=60)


def view(s: Stored) -> dict:
    kind = KINDS[s.kind]
    settings = Settings.model_validate(s.settings)  # fills in what older connections were saved without
    mapping = kind.mapping | settings.mapping
    return {"id": s.id, "name": s.name, "kind": s.kind, "title": kind.title, "role": kind.role,
            "readable": None if s.readable is None else len(s.readable), "explorable": may_explore(s),
            "settings": settings.model_dump(mode="json") | {"mapping": {k: v.model_dump() for k, v in mapping.items()}}}


async def stored(session, at: Access, system_id: uuid.UUID) -> Stored:
    found = await at.find(session, Stored, system_id)
    if found is None:
        raise ScenarioError("This system is no longer connected.")
    return found


def _place(s: Settings) -> tuple:
    """Where a password is sent, and how. If any of it changes, the stored one is not used."""
    return s.url, s.host, s.port, s.tls, s.database, s.username, s.sign_in


async def _complete(session, at: Access, body: SystemInput, old_id: uuid.UUID | None) -> System:
    """With the stored password if none was typed, but never for another address, database or user."""
    if body.kind not in KINDS or body.kind == "file":
        raise HTTPException(422, "This kind of system is not supported.")
    for field in KINDS[body.kind].needs:
        if not getattr(body.settings, field):
            raise HTTPException(422, f"Enter the {NAMES.get(field, field)}.")
    sign_in = body.settings.sign_in
    for field in SIGN_IN_NEEDS.get(sign_in.how, []) if "sign_in" in KINDS[body.kind].needs else []:
        if not getattr(sign_in, field):
            raise HTTPException(422, f"Enter the {NAMES.get(field, field)}.")
    if unknown := set(body.settings.mapping) - set(KINDS[body.kind].mapping):
        raise HTTPException(422, f"Unknown data in the mapping: {', '.join(sorted(unknown))}.")
    for name, spec in body.settings.mapping.items():
        if set(spec.fields) != set(KINDS[body.kind].mapping[name].fields):
            raise HTTPException(422, f"The mapping of {name} must name every field.")
    secret = body.secret if body.secret and body.secret.get_secret_value() else None
    if secret is None and old_id:
        old = await stored(session, at, old_id)
        if old.kind == body.kind and _place(Settings.model_validate(old.settings)) == _place(body.settings):
            secret = decrypt(at.settings, old.secret)
    if secret is None and "sign_in" in KINDS[body.kind].needs and sign_in.how == "none":
        secret = SecretStr("")
    if secret is None:
        raise HTTPException(422, "Enter the password or key. It is needed again when the address or user changes.")
    return System(name=body.name, kind=body.kind, settings=body.settings, secret=secret)


@router.get("/systems/kinds")
async def kinds(at: Viewer) -> list[dict]:
    return [{"kind": k, **v.model_dump(include={"title", "role", "needs", "mapping"})} for k, v in KINDS.items() if k != "file"]


async def all_systems(session, workspace_id: uuid.UUID) -> list[Stored]:
    return list(await session.scalars(select(Stored).where(Stored.workspace_id == workspace_id)
                                      .order_by(Stored.created_at)))


@router.get("/systems")
async def list_systems(at: Viewer) -> list[dict]:
    """Addresses and user names are only for those who connect systems."""
    async with at.sessions() as session:
        found = [view(s) for s in await all_systems(session, at.workspace_id)]
    return found if at.can(Right.CONNECT) else [{k: v for k, v in s.items() if k != "settings"} for s in found]


@router.post("/systems", status_code=201)
@router.put("/systems/{system_id}")
async def save_system(body: SystemInput, at: Connector, system_id: uuid.UUID | None = None) -> dict:
    try:
        async with at.sessions.begin() as session:
            system = await _complete(session, at, body, system_id)
            row = await stored(session, at, system_id) if system_id else Stored(id=uuid.uuid4(), workspace_id=at.workspace_id)
            if system_id and (row.kind != body.kind or _place(Settings.model_validate(row.settings)) != _place(body.settings)):
                row.readable = None  # another place or account: choose again
            row.name, row.kind = body.name.strip(), body.kind
            row.settings, row.secret = body.settings.model_dump(), encrypt(at.settings, system.secret)
            session.add(row)
            at.note(session, f"{'changed' if system_id else 'connected'} {row.name}")
            await session.flush()
            return view(row)
    except SecretError as error:
        raise HTTPException(409, str(error)) from None
    except ScenarioError as error:
        raise HTTPException(404, str(error)) from None


@router.delete("/systems/{system_id}", status_code=204)
async def remove_system(system_id: uuid.UUID, at: Connector) -> None:
    """Forgets the system and its password. Plans made with its data stay."""
    async with at.sessions.begin() as session:
        try:
            found = await stored(session, at, system_id)
            at.note(session, f"disconnected {found.name}")
            await session.delete(found)
        except ScenarioError as error:
            raise HTTPException(404, str(error)) from None


@router.post("/systems/test")
async def try_system(body: SystemInput, at: Connector) -> dict:
    """Reads everything the system is used for, once, and says how much there is."""
    try:
        async with at.sessions() as session:
            system = await _complete(session, at, body, body.id)
        kind = KINDS[system.kind]
        if kind.role == "any":
            return {"ok": True, "message": await try_out(connect(system.name, system.kind, system.settings, system.secret))}
        sets = list(kind.mapping) or [kind.check]
        today = datetime.now(UTC).date()
        rows = await read(system, sets, today, today + timedelta(14))
    except SecretError as error:
        raise HTTPException(409, str(error)) from None
    except (DataProblem, ScenarioError, ConnectProblem) as error:
        return {"ok": False, "message": str(error)}
    for name, spec in kind.mapping.items():
        # A field that is empty everywhere is most likely mapped to the wrong name.
        for field in spec.fields:
            if rows[name] and field in rows[name][0] and all(r[field] is None for r in rows[name]):
                return {"ok": False, "message": f"It answers, but “{field}” in {name} is always empty. Check the field "
                                                f"name “{system.mapping()[name].fields[field]}”."}
    if not kind.mapping:
        return {"ok": True, "message": f"It works. Company: {rows[kind.check][0]['name']}."}
    return {"ok": True, "message": "It works. Found " + ", ".join(f"{len(rows[k])} {k}" for k in sets) + "."}


async def gather(at: Access, wish: PlanRequest) -> tuple[dict, dict]:
    """Read both systems and build a scenario. Returns its data and where they came from."""
    if wish.pack not in RECIPES:
        raise ScenarioError(f"Choose one of: {', '.join(RECIPES)}.")
    role, erp_sets, convert, usual = RECIPES[wish.pack]
    try:
        zone = ZoneInfo(wish.time_zone)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise ScenarioError("Unknown time zone. Use a name such as Europe/Vienna.") from None
    today = datetime.now(zone).date()
    start = wish.start or today + timedelta(7 - today.weekday())
    days = wish.days or usual
    async with at.sessions() as session:
        rows = [await stored(session, at, i) for i in (wish.erp_id, wish.other_id)]
    if [KINDS[r.kind].role for r in rows] != ["erp", role]:
        raise ScenarioError(f"This plan needs an ERP and a {role} system.")
    try:
        erp, other = [System(name=r.name, kind=r.kind, settings=r.settings, secret=decrypt(at.settings, r.secret))
                      for r in rows]
        last = start + timedelta(days - 1)
        from_erp, from_other = await asyncio.gather(
            read(erp, erp_sets, start, last), read(other, list(other.mapping()), start, last))
        data, notes = convert(from_erp, from_other, start, days, zone)
    except (DataProblem, SecretError) as error:
        raise ScenarioError(str(error)) from None
    return checked(wish.pack, data), {
        "systems": [r.name for r in rows], "read_at": datetime.now(UTC).isoformat(), "notes": notes,
        "request": wish.model_copy(update={"start": start, "days": days}).model_dump(mode="json")}


async def gather_people(at: Access, system_id: uuid.UUID, start: date, days: int) -> tuple[dict, str]:
    """People, absences and work areas from a workforce planner, and its name."""
    async with at.sessions() as session:
        row = await stored(session, at, system_id)
    if KINDS[row.kind].role != "workforce":
        raise ScenarioError(f"{row.name} is not a workforce planner.")
    try:
        system = System(name=row.name, kind=row.kind, settings=row.settings, secret=decrypt(at.settings, row.secret))
        return await read(system, ["people", "absences", "stations"], start, start + timedelta(days - 1)), row.name
    except (DataProblem, SecretError) as error:
        raise ScenarioError(str(error)) from None


def scenario_from(workspace_id: uuid.UUID, pack: str, data: dict, origin: dict, conversation_id: uuid.UUID,
                  parent: SavedScenario | None = None) -> SavedScenario:
    name = data["name"]
    if parent:
        name = f"{name[:150]}, read {datetime.now(ZoneInfo(origin['request']['time_zone'])):%d %b %H:%M}"
    return SavedScenario(id=uuid.uuid4(), workspace_id=workspace_id, conversation_id=conversation_id, pack=pack,
                         name=name, data=data | {"name": name}, origin=origin, parent_id=parent.id if parent else None)


@router.post("/systems/plan", status_code=201)
async def plan_from_systems(body: PlanRequest, at: Planner) -> dict:
    try:
        data, origin = await gather(at, body)
    except ScenarioError as error:
        raise HTTPException(422, str(error)) from None
    async with at.sessions.begin() as session:
        c = Conversation(id=uuid.uuid4(), workspace_id=at.workspace_id, title=data["name"][:200])
        session.add(c)
        await session.flush()
        s = scenario_from(at.workspace_id, body.pack, data, origin, c.id)
        session.add(s)
        await session.flush()
        await jobs.submit(session, new_run(s))
    return {"conversation_id": c.id, "scenario_id": s.id}


@router.post("/scenarios/{scenario_id}/refresh", status_code=201)
async def read_again(scenario_id: uuid.UUID, at: Planner) -> dict:
    """The same question with today's data, as a new version. Changes made by hand are not carried over."""
    async with at.sessions() as session:
        old = await at.find(session, SavedScenario, scenario_id)
    if old is None or not old.origin:
        raise HTTPException(404, "This plan was not made from a connected system.")
    asked = old.origin["request"]
    try:
        if "matches" in asked:
            data, origin = await gather_matched(at, Request_.model_validate(asked))
        else:
            data, origin = await gather(at, PlanRequest.model_validate(asked))
    except ScenarioError as error:
        raise HTTPException(422, str(error)) from None
    async with at.sessions.begin() as session:
        s = scenario_from(at.workspace_id, old.pack, data, origin, old.conversation_id, old)
        s.filled = old.filled  # what the user was never asked is still open
        session.add(s)
        await session.flush()
        await jobs.submit(session, new_run(s))
    return {"scenario_id": s.id}
