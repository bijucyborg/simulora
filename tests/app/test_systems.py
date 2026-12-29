"""Connected systems through the API, with recorded data instead of live systems."""
import json
import os
import uuid
from pathlib import Path

import pytest
from conftest import as_owner

from app import systems
from data.sources import Settings

pytestmark = [pytest.mark.usefixtures("worker"),
              pytest.mark.skipif(not os.environ.get("TEST_DB_PORT"), reason="no TEST_DB_PORT: needs PostgreSQL")]
RECORDS = Path(__file__).parents[1] / "data"
ERP = {"name": "ERP", "kind": "odoo", "secret": "pw-secret",
       "settings": {"url": "https://erp.example", "database": "d", "username": "u"}}
STAFF = {"name": "Staff", "kind": "rest_workforce", "secret": "key-secret", "settings": {"url": "https://hr.example"}}


@pytest.fixture
def reads(monkeypatch):
    """Every read, with the password that was used."""
    seen, records = [], json.loads((RECORDS / "shift.json").read_text())

    async def read(system, datasets, first, last):
        seen.append((system.settings.url, system.secret.get_secret_value()))
        return {k: (records["erp"] | records["other"])[k] for k in datasets}
    monkeypatch.setattr(systems, "read", read)
    return seen


def test_plan_and_read_again(client, reads):
    erp, staff = (client.post("~/systems", json=s).json()["id"] for s in (ERP, STAFF))
    wish = {"pack": "shift_planning", "erp_id": erp, "other_id": staff, "start": "2026-12-28", "days": 5}
    made = client.post("~/systems/plan", json=wish)
    assert made.status_code == 201
    url = f"~/conversations/{made.json()['conversation_id']}/scenarios"
    [s] = client.get(url).json()
    assert s["origin"]["systems"] == ["ERP", "Staff"] and s["origin"]["notes"] and s["run"]
    assert "Parts in stock" in [x["title"] for x in s["assumptions"]]
    assert client.post(f"~/scenarios/{s['id']}/refresh").status_code == 201
    first, second = client.get(url).json()
    assert second["parent_id"] == first["id"] and second["name"] != first["name"]
    assert ("https://erp.example", "pw-secret") in reads
    wrong = client.post("~/systems/plan", json=wish | {"other_id": erp})
    assert wrong.status_code == 422 and "workforce" in wrong.json()["detail"]
    assert client.delete(f"~/systems/{staff}").status_code == 204
    assert client.post(f"~/scenarios/{s['id']}/refresh").status_code == 422  # it is gone, the plans are not
    assert len(client.get(url).json()) == 2


def test_passwords_stay_put(client, reads):
    made = client.post("~/systems", json=ERP)
    assert "pw-secret" not in made.text + client.get("~/systems").text
    system_id = made.json()["id"]
    again = {k: v for k, v in ERP.items() if k != "secret"} | {"id": system_id}
    assert client.post("~/systems/test", json=again).json()["ok"] and reads[-1][1] == "pw-secret"
    for change in ({"url": "https://evil.example"}, {"database": "x"}, {"username": "x"}):
        moved = again | {"settings": ERP["settings"] | change}
        assert client.post("~/systems/test", json=moved).status_code == 422
        assert client.put(f"~/systems/{system_id}", json=moved).status_code == 422
    assert client.put(f"~/systems/{system_id}", json=again | {"name": "New"}).json()["name"] == "New"
    assert client.put(f"~/systems/{uuid.uuid4()}", json=ERP).status_code in (200, 404)


def test_an_empty_field_points_at_the_mapping(client, reads, monkeypatch):
    real = systems.read

    async def read(*args):
        rows = await real(*args)
        rows["people"] = [p | {"name": None} for p in rows["people"]]
        return rows
    monkeypatch.setattr(systems, "read", read)
    said = client.post("~/systems/test", json=STAFF).json()
    assert not said["ok"] and "displayName" in said["message"]


def test_connections_saved_before_newer_settings_existed(client, settings):
    """The screen needs every setting. One that was missing made "Your systems" blank."""
    system_id = client.post("~/systems", json=ERP).json()["id"]
    as_owner(settings, ("UPDATE systems SET settings = $1 WHERE id = $2", json.dumps(ERP["settings"] | {"mapping": {}}), uuid.UUID(system_id)))
    [found] = [s for s in client.get("~/systems").json() if s["id"] == system_id]
    assert found["settings"] == Settings.model_validate(ERP["settings"]).model_dump(mode="json")
