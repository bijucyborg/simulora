"""Everything the interface does without an AI model."""
import dataclasses
import io
import os
import time
import uuid

import pytest
from openpyxl import load_workbook
from small import SMALL

from agent.paths import Change, apply
from app import export, main
from app import packs as registry
from app.packs import PACKS, check_again, execute

needs_db = pytest.mark.skipif(not os.environ.get("TEST_DB_PORT"), reason="no TEST_DB_PORT: needs PostgreSQL")


@pytest.fixture
def small_demo(monkeypatch):
    pack = PACKS["load_planning"]
    monkeypatch.setitem(registry.PACKS, "load_planning",
                        dataclasses.replace(pack, demo=lambda: pack.scenario.model_validate(SMALL)))


def finished(client, conversation):
    for _ in range(150):
        found = client.get(f"~/conversations/{conversation}/scenarios").json()
        if all(s["run"] and s["run"]["status"] in ("succeeded", "failed") for s in found):
            return found
        time.sleep(0.2)
    raise AssertionError("the plans were not finished")


@needs_db
@pytest.mark.usefixtures("worker", "small_demo")
def test_demo_change_compare_and_export(client):
    made = client.post("~/demos", json={"pack": "load_planning"}).json()
    [first] = finished(client, made["conversation_id"])
    assert first["run"]["status"] == "succeeded" and first["assumptions"][0]["title"] == "Orders"

    url = f"~/scenarios/{first['id']}/changes"
    change = {"op": "set", "path": "services[s].cost_cents.20", "value": "200000"}
    second_id = client.post(url, json={"changes": [change]}).json()["scenario_id"]
    first, second = finished(client, made["conversation_id"])
    assert first["data"]["services"][0]["cost_cents"]["20"] == 123400  # the planned one stays
    assert (second["id"], second["parent_id"], second["name"]) == (second_id, first["id"], "Small (version 2)")
    third_id = client.post(url.replace(first["id"], second_id), json={"changes": [change]}).json()["scenario_id"]
    assert finished(client, made["conversation_id"])[2]["name"] == "Small (version 3)"

    found = client.get("~/compare", params={"first": first["id"], "second": third_id}).json()
    assert next(r for r in found["figures"] if r["figure"] == "Freight cost")["difference"] == "+766.00 EUR"

    file = client.get(f"~/runs/{first['run']['id']}/export.xlsx")
    assert file.headers["content-disposition"] == 'attachment; filename="Small.xlsx"'
    assert load_workbook(io.BytesIO(file.content)).sheetnames == [
        "Summary", "Departures", "Loading order", "Pallet contents", "How it was made"]


@needs_db
@pytest.mark.usefixtures("worker", "small_demo")
def test_mistakes_are_explained_and_change_nothing(client):
    made = client.post("~/demos", json={"pack": "load_planning"}).json()
    [s] = finished(client, made["conversation_id"])
    for path, value in (("orders[nope].quantity", "5"), ("orders[o].quantity", '"many"'), ("orders[o].quantity", "0")):
        r = client.post(f"~/scenarios/{s['id']}/changes", json={"changes": [
            {"op": "set", "path": path, "value": value}]})
        assert r.status_code == 422 and isinstance(r.json()["detail"], str)
    assert len(finished(client, made["conversation_id"])) == 1
    assert client.post("~/demos", json={"pack": "nope"}).status_code == 404
    assert client.get("~/compare", params={"first": s["id"], "second": str(uuid.uuid4())}).status_code == 404
    assert client.get(f"~/runs/{uuid.uuid4()}/export.xlsx").status_code == 404


@pytest.mark.parametrize("name", list(PACKS))
def test_every_assumption_can_be_changed(name):
    """Each path on screen must lead to the value it shows."""
    pack = PACKS[name]
    data = pack.demo().model_dump(mode="json")
    entries = [e for s in pack.assumptions(pack.demo()) for r in s.rows for e in r.entries]
    assert all(bool(e.path) == (e.kind != "text") for e in entries)
    changes = [Change(op="set", path=e.path, value=e.model_dump_json(include={"value"})[9:-1]) for e in entries if e.path]
    changed, done = apply(data, changes)
    assert changed == data and len(done) == len(changes)


@pytest.mark.parametrize("name", list(PACKS))
def test_the_record_shows_how_a_plan_was_made(name, monkeypatch):
    """Real numbers from the solver, the checker and the simulation, and a second look that notices tampering."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    scenario = PACKS[name].demo().model_dump(mode="json")
    result = execute(name, scenario)
    method = result["method"]
    assert [t["name"] for t in method["tools"]] == ["OR-Tools", "SimPy"] and not method["ai_key_here"]
    assert len(method["solves"]) == 3 and all(x["choices"] > 10 and x["limits"] > 1 and x["gap"] is not None for x in method["solves"])
    assert all(r["cases"] > 0 for r in method["rules"]) and method["simulation"]["runs"] == 200
    if name == "shift_planning":
        assert method["choice"]["tried"] >= 1 and method["choice"]["calm"]
        assert {t["name"]: t["result"] for t in method["tests"]}["Keeps every rule"] == "passed" and len(method["tests"]) == 5
    again = check_again(name, scenario, None, result)
    assert again["broken"] == 0 and again["same"] and again["rules"] == method["rules"]
    plan = result["plan"]
    cost = "labour_cost_cents" if name == "shift_planning" else "freight_cost_cents"
    plan[cost] -= 500
    assert check_again(name, scenario, None, result)["broken"] == 1
    result["reliability"]["all_on_time"] += 0.1
    assert not check_again(name, scenario, None, result)["same"]


def test_shift_export_has_no_formulas():
    scenario = PACKS["shift_planning"].demo()
    scenario.workers[0].name = "=1+1"
    scenario = scenario.model_dump(mode="json")
    scenario["rules"]["slack_percent"] = 0
    result = execute("shift_planning", scenario)
    book = load_workbook(io.BytesIO(export.workbook("shift_planning", scenario, result)))
    assert book.sheetnames == ["Summary", "Roster", "Work", "Orders", "How it was made"]
    assert book["Roster"].max_row == len(result["plan"]["assignments"]) + 1
    assert all(cell.data_type != "f" for sheet in book for row in sheet.iter_rows() for cell in row)


@needs_db
def test_interface_is_served_with_a_content_policy(signed_app, tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<title>or-simul</title>")
    monkeypatch.setattr(main, "WEB", tmp_path)
    with signed_app() as c:
        page = c.get("/")
        assert "or-simul" in page.text and "default-src 'self'" in page.headers["content-security-policy"]
        assert c.get("/api/packs").json()[0]["about"]
        assert c.get("/health/live").status_code == 200

