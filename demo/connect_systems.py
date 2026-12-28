"""Connects the three example systems to the first workspace, unless they already are."""
import asyncio
from types import SimpleNamespace

from fastapi import HTTPException

from app.access import Access
from app.config import Settings
from app.connections import Choice, choose, list_collections
from app.db import make_engine, make_sessions
from app.models import FIRST
from app.systems import SystemInput, list_systems, save_system, try_system

SYSTEMS = [
    ("Example ERP (Odoo)", "odoo", {"url": "http://erp:8069", "database": "erp", "username": "admin"}, "admin"),
    ("Example workforce planner", "rest_workforce", {"url": "http://example-systems:8200/workforce"}, "demo-workforce-key"),
    ("Example TMS", "rest_tms", {"url": "http://example-systems:8200/tms"}, "demo-tms-key"),
]


async def main():
    settings = Settings()
    engine = make_engine(settings)
    at = Access(SimpleNamespace(name="Example set-up"), FIRST, "admin", make_sessions(engine, FIRST), settings)
    have = {s["name"] for s in await list_systems(at)}
    try:
        for name, kind, where, secret in SYSTEMS:
            system = SystemInput(name=name, kind=kind, settings=where, secret=secret)
            print(name, "-", (await try_system(system, at))["message"])
            if name not in have:
                made = await save_system(system, at)
                if kind == "odoo":  # what the page would suggest
                    found = await list_collections(made["id"], at)
                    await choose(made["id"], Choice(collections=[c["id"] for c in found if c["chosen"]]), at)
    except HTTPException as error:
        raise SystemExit(f"Could not connect the example systems: {error.detail}") from None
    finally:
        await engine.dispose()


asyncio.run(main())
