"""The kinds of systems that can be connected, and how each is read. Reading only: nothing is ever written back."""
from __future__ import annotations

import asyncio
import ipaddress
import json
import os
from datetime import date
from typing import Literal
from urllib.parse import urljoin, urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from connect.web import SignIn

from . import DataProblem

CONNECTOR_URL = os.environ.get("CONNECTOR_URL", "http://127.0.0.1:8100")
MAX_PAGES, MAX_BYTES = 200, 50_000_000
PROBLEMS = {
    "unreachable": "{name} did not answer. Check the address and that the system is running.",
    "sign_in": "{name} refused the sign-in. Check the user name, the password or key, and the database name.",
    "too_much": "{name} holds more records than can be read at once.",
}
FAILED = "{name} could not be read. The system may be a version that is not supported, or the user may lack rights."


class DataSet(BaseModel):
    """Where a REST system keeps something, and what it calls the fields we need. Dots reach into nested values."""
    model_config = ConfigDict(extra="forbid")
    path: str = Field(max_length=500, description="{from} and {to} are replaced by the first and last day")
    fields: dict[str, str]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(default="", max_length=500)
    host: str = Field(default="", max_length=253, pattern=r"^[A-Za-z0-9_.:-]*$", description="For databases")
    port: int | None = Field(default=None, ge=1, le=65535)
    tls: bool = True
    sign_in: SignIn = Field(default_factory=SignIn)
    description: str = Field(default="", max_length=500, description="Where the OpenAPI description is, if not openapi.json")
    paths: list[str] = Field(default_factory=list, max_length=50, description="What to read, if there is no description")
    database: str = Field(default="", max_length=200)
    username: str = Field(default="", max_length=200)
    mapping: dict[str, DataSet] = Field(default_factory=dict)

    @field_validator("url")
    @classmethod
    def _address(cls, value: str) -> str:
        if not value.strip():
            return ""
        parts = urlsplit(value.strip())
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
            raise ValueError("Enter a full address, such as https://erp.example.org, without a password in it.")
        try:
            blocked = ipaddress.ip_address(parts.hostname).is_link_local  # where clouds hand out credentials
        except ValueError:
            blocked = parts.hostname.endswith(".internal")
        if blocked:
            raise ValueError("This address cannot be used.")
        return value.strip().rstrip("/")


class Kind(BaseModel):
    title: str
    role: Literal["erp", "workforce", "transport", "any"]
    needs: list[str]
    check: str = ""  # the data set read to test a connection
    mapping: dict[str, DataSet] = Field(default_factory=dict)


ODOO_SHIFT = ["company", "outgoing", "incoming", "products", "boms", "bom_lines", "operations", "workcenters"]
ODOO_LOAD = ["company", "outgoing", "deliveries", "partners", "products", "packagings", "package_types"]

KINDS = {
    "odoo": Kind(title="Odoo", role="erp", needs=["url", "database", "username"], check="company"),
    "rest_workforce": Kind(title="Workforce planner (REST)", role="workforce", needs=["url"], check="shifts", mapping={
        "people": DataSet(path="/api/employees", fields={
            "id": "employeeNumber", "name": "displayName", "skills": "qualifications",
            "hours_per_week": "contract.hoursPerWeek", "cost_per_hour": "cost.perHour", "currency": "cost.currency"}),
        "absences": DataSet(path="/api/absences?from={from}&to={to}", fields={
            "person": "employeeNumber", "first_day": "firstDay", "last_day": "lastDay"}),
        "shifts": DataSet(path="/api/shift-patterns", fields={
            "id": "code", "name": "label", "start": "startsAt", "end": "endsAt", "break_minutes": "breakMinutes"}),
        "stations": DataSet(path="/api/work-areas", fields={"id": "code", "name": "label", "places": "places"})}),
    "rest_tms": Kind(title="Transport management (REST)", role="transport", needs=["url"], check="equipment", mapping={
        "departures": DataSet(path="/v2/departures?from={from}&to={to}", fields={
            "id": "departureNo", "name": "title", "mode": "transportMode", "destination": "destination.code",
            "leaves": "etd", "arrives": "eta", "capacity": "freeUnits", "delay_minutes": "averageDelayMinutes",
            "prices": "rates", "price_type": "equipment", "price": "amount", "currency": "currency"}),
        "equipment": DataSet(path="/v2/equipment", fields={
            "id": "code", "name": "label", "length_mm": "inside.length", "width_mm": "inside.width",
            "height_mm": "inside.height", "payload_kg": "payloadKg"})}),
    # These hold anything. The assistant finds out what, within what an Integrator allows.
    "rest": Kind(title="Web service (REST)", role="any", needs=["url", "sign_in"]),
    "odata": Kind(title="OData service, such as SAP or Dynamics", role="any", needs=["url", "sign_in"]),
    "postgres": Kind(title="PostgreSQL database", role="any", needs=["host", "database", "username"]),
    "sqlserver": Kind(title="SQL Server database", role="any", needs=["host", "database", "username"]),
    "file": Kind(title="File", role="any", needs=[]),
    "document": Kind(title="Document", role="any", needs=[]),
}
IN_PRICE = {"price_type", "price", "currency"}  # these are looked up in each entry of "prices"


class System(BaseModel):
    """A connection, ready to be read."""
    name: str
    kind: str
    settings: Settings
    secret: SecretStr

    def problem(self, code: str) -> DataProblem:
        return DataProblem(PROBLEMS.get(code, FAILED).format(name=self.name))

    def mapping(self) -> dict[str, DataSet]:
        return KINDS[self.kind].mapping | self.settings.mapping


def dig(row: object, path: str) -> object:
    for part in path.split("."):
        row = row.get(part) if isinstance(row, dict) else None
    return row


async def _odoo(system: System, dataset: str, client: httpx.AsyncClient) -> list[dict]:
    s = system.settings
    try:
        response = await client.post(f"{CONNECTOR_URL}/read", timeout=90, json={
            "connector": "odoo", "dataset": dataset, "settings": {
                "url": s.url, "database": s.database, "username": s.username,
                "password": system.secret.get_secret_value()}})
        content = response.json()
    except (httpx.HTTPError, ValueError):
        raise DataProblem("The connector service is not running, so business systems cannot be read.") from None
    if response.status_code != 200:
        raise system.problem(content.get("problem", ""))
    return content["rows"]


async def _rest(system: System, dataset: str, client: httpx.AsyncClient, first: date, last: date) -> list[dict]:
    spec = system.mapping()[dataset]
    base = system.settings.url
    url = base + "/" + spec.path.replace("{from}", str(first)).replace("{to}", str(last)).lstrip("/")
    rows: list = []
    for _ in range(MAX_PAGES):
        try:
            response = await client.get(url, timeout=30, headers={
                "Authorization": f"Bearer {system.secret.get_secret_value()}", "Accept": "application/json"})
        except (httpx.HTTPError, httpx.InvalidURL):
            raise system.problem("unreachable") from None
        if response.status_code in (401, 403):
            raise system.problem("sign_in")
        if response.status_code != 200:
            raise DataProblem(f"{system.name} has nothing at {spec.path.split('?')[0]} (answer {response.status_code}).")
        if len(response.content) > MAX_BYTES:
            raise system.problem("too_much")
        try:
            content = response.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise DataProblem(f"{system.name} did not answer with data at {spec.path.split('?')[0]}.") from None
        found = content if isinstance(content, list) else next(
            (content[k] for k in ("data", "items", "results", "value") if isinstance(content.get(k), list)), None)
        if found is None:
            raise DataProblem(f"{system.name} did not answer with a list at {spec.path.split('?')[0]}.")
        rows += found
        following = content.get("next") if isinstance(content, dict) else None
        if not following:
            break
        url = urljoin(url, str(following))
        if urlsplit(url)[:2] != urlsplit(base)[:2]:  # the key must not leave for another address
            raise DataProblem(f"{system.name} points to another address for its next page, which is not followed.")
    else:
        raise system.problem("too_much")
    fields = {k: v for k, v in spec.fields.items() if not ("prices" in spec.fields and k in IN_PRICE)}
    out = [{k: dig(row, v) for k, v in fields.items()} for row in rows]  # everything else is dropped here
    if "prices" in spec.fields:
        for row in out:
            row["prices"] = [{k: dig(p, spec.fields[k]) for k in IN_PRICE} for p in row["prices"] or []]
    return out


async def read(system: System, datasets: list[str], first: date, last: date) -> dict[str, list[dict]]:
    gate = asyncio.Semaphore(4)
    async with httpx.AsyncClient(follow_redirects=False) as client:
        async def one(dataset: str) -> list[dict]:
            async with gate:
                if system.kind == "odoo":
                    return await _odoo(system, dataset, client)
                return await _rest(system, dataset, client, first, last)
        return dict(zip(datasets, await asyncio.gather(*map(one, datasets)), strict=True))
