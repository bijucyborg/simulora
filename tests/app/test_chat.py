"""The assistant with a scripted model: real tools, real database, no AI provider."""
import asyncio
import json
import os
import time
from pathlib import Path

import pytest
from conftest import as_owner
from scripted import say, scripted, use
from small import SMALL

pytestmark = [pytest.mark.usefixtures("worker"),
              pytest.mark.skipif(not os.environ.get("TEST_DB_PORT"), reason="no TEST_DB_PORT: needs PostgreSQL")]

class Script:
    """Plays one step per model request. A step sees the results so far and returns a reply or a tool call."""

    def __init__(self, *steps):
        self.steps, self.results, self.retries = list(steps), [], []

    def __call__(self, request):
        for part in request.messages[-1].content:
            if part.tool_response:
                out = part.tool_response.output
                refused = isinstance(out, dict) and "problem" in out
                (self.retries if refused else self.results).append(out["problem"] if refused else out)
            elif len(request.messages) > 2:  # after the instructions and the first message
                self.retries.append(part.text)
        step = self.steps.pop(0)
        step = step(self.results) if callable(step) else step
        return say(step) if isinstance(step, str) else use(*step)


def chat(start, script, text="Hello", conversation=None):
    with start(scripted(script)) as client:
        if conversation is None:
            client.put("~/model", json={"choice": {"provider": "compatible", "model": "x",
                                                      "endpoint": "http://localhost:1/v1"}}).raise_for_status()
            conversation = client.post("~/conversations").json()["id"]
        body = client.post(f"~/conversations/{conversation}/messages", json={"text": text}).text
        events = [(e.split("\n")[0][7:], json.loads(e.split("\n")[1][6:])) for e in body.strip().split("\n\n")
                  if e.startswith("event")]
        return conversation, events, client.get(f"~/conversations/{conversation}").json()


def test_plan_what_if_and_compare(signed_app):
    script = Script(
        ("create_scenario", {"pack": "load_planning", "data_json": json.dumps(SMALL)}),
        lambda r: ("run_plan", {"scenario_id": r[0]["scenario_id"]}),
        lambda r: ("update_scenario", {"scenario_id": r[0]["scenario_id"], "changes": [
            {"op": "multiply", "path": "services[s].cost_cents.20", "value": "2"}]}),
        lambda r: ("run_plan", {"scenario_id": r[2]["scenario_id"]}),
        lambda r: ("compare_scenarios", {"first_scenario_id": r[0]["scenario_id"],
                                         "second_scenario_id": r[2]["scenario_id"]}),
        lambda r: ("inspect_result", {"run_id": r[1]["run_id"], "path": "plan.pallets"}),
        lambda r: ("run_simulation", {"scenario_id": r[0]["scenario_id"], "settings_json": '{"runs": 50}'}),
        "It costs 1,234.00 EUR now and 2,468.00 EUR afterwards.")
    _, events, saved = chat(signed_app, script, "Plan it")
    answer = events[-1][1]
    assert events[-1][0] == "answer" and answer["text"] == "It costs 1,234.00 EUR now and 2,468.00 EUR afterwards."
    assert answer["unverified_numbers"] == [] and answer["how"]["numbers_checked"] == 2 and answer["how"]["model_calls"] == 8
    steps = answer["how"]["steps"]
    assert steps[0]["did"] == "Set up “Small”" and steps[1]["did"] == "Made a plan for “Small” and tested it"
    assert "OR-Tools" in steps[1]["by"] and steps[1]["run_id"] and steps[6]["by"] == "SimPy"
    assert saved["messages"][1]["how"] == answer["how"]
    assert ("progress", {"text": "Planning “Small”"}) in events
    with signed_app() as client:
        calls = client.get(f"~/conversations/{saved['id']}/answers/1/record").json()["calls"]
        record = client.get(f"~/runs/{steps[1]['run_id']}/record").json()
        assert client.get(f"~/conversations/{saved['id']}/answers/0/record").status_code == 404
        repeated = client.post(f"~/runs/{steps[1]['run_id']}/repeat").json()["run_id"]
        for _ in range(100):
            if (again := client.get(f"~/runs/{repeated}").json())["result"]:
                break
            time.sleep(0.2)
    assert [c["kind"] for c in calls] == ["instructions", *["model", "tool"] * 7, "model"]
    assert calls[1]["asked_for"] == ["create_scenario"] and "a tested planner" in calls[0]["text"] and calls[-1]["wrote"] == answer["text"]
    assert calls[2]["tool"] == "create_scenario" and json.loads(calls[2]["input"]["data_json"]) == SMALL
    assert calls[4]["input"] == {"scenario_id": script.results[0]["scenario_id"]} and calls[4]["output"] == script.results[1]
    assert record["input"]["name"] == "Small" and "max_deterministic_time" in record["solver_calls"][0]["raw"][0]["parameters"]
    assert "CpSolverResponse" in record["solver_calls"][0]["raw"][0]["log"]
    assert again["result"]["method"]["fingerprints"] == record["fingerprints"] and "record" not in again["result"]
    first, _, changed, _, comparison, pallets, simulation = script.results
    assert changed["copied"] and changed["scenario_id"] != first["scenario_id"]  # planned scenarios stay as they were
    cost = next(r for r in comparison["figures"] if r["figure"] == "Freight cost")
    assert (cost["difference"], cost["difference_percent"]) == ("+1,234.00 EUR", "+100.0%")
    assert pallets[0]["weight_g"] == 265_000 and simulation["settings"]["runs"] == 50
    assert [s["name"] for s in saved["scenarios"]] == ["Small", "Small (version 2)"]
    assert saved["title"] == "Plan it" and [m["role"] for m in saved["messages"]] == ["user", "assistant"]


def test_invented_numbers_are_sent_back(signed_app):
    script = Script("It costs 777 EUR.", "I have not planned anything yet.")
    _, events, _ = chat(signed_app, script)
    assert events[-1][1]["text"] == "I have not planned anything yet." and "777" in script.retries[0]


def test_stubborn_numbers_are_flagged(signed_app):
    conversation, events, _ = chat(signed_app, Script(*["It costs 777 EUR."] * 3))
    assert events[-1][1]["unverified_numbers"] == ["777"]
    # Our own correction named the number. That must not make it count as known in the next message.
    _, events, _ = chat(signed_app, Script(*["It costs 777 EUR."] * 3), conversation=conversation)
    assert events[-1][1]["unverified_numbers"] == ["777"]


def test_history_carries_over_and_conversations_are_separate(signed_app):
    script = Script(("create_scenario", {"pack": "load_planning", "data_json": json.dumps(SMALL)}), "Done.")
    first, _, _ = chat(signed_app, script)
    scenario_id = script.results[0]["scenario_id"]
    again = Script(("inspect_scenario", {"scenario_id": scenario_id, "path": "orders[o].quantity"}), "It is 24.")
    _, events, saved = chat(signed_app, again, "And?", conversation=first)
    assert again.results == [24] and events[-1][0] == "answer" and len(saved["messages"]) == 4
    other = Script(("inspect_scenario", {"scenario_id": scenario_id}), "I cannot see it.")
    chat(signed_app, other)
    assert "no such scenario" in other.retries[0]


def test_bad_changes_are_explained_to_the_model(signed_app):
    script = Script(
        ("create_scenario", {"pack": "load_planning", "data_json": json.dumps(SMALL)}),
        lambda r: ("update_scenario", {"scenario_id": r[0]["scenario_id"], "changes": [
            {"op": "set", "path": "orders[o].destination_id", "value": '"mars"'}]}),
        "That is not possible.")
    chat(signed_app, script)
    assert "no departure goes" in script.retries[0]


def test_provider_failure_gives_a_clean_message(signed_app, caplog, capfd):
    def fail(request):
        raise RuntimeError("key sk-secret")

    _, events, saved = chat(signed_app, fail)
    seen = json.dumps(events) + caplog.text + "".join(capfd.readouterr())  # Genkit writes to the terminal, not to logging
    assert events[-1][0] == "error" and "sk-secret" not in seen and saved["messages"] == []


def test_questions_are_asked_and_answered(signed_app):
    asked = {"question": "Which site?", "choices": ["North", "South"]}
    conversation, events, saved = chat(signed_app, Script(("ask_user", asked)), "Plan it")
    assert events[-1][1]["text"] == "Which site?" and events[-1][1]["choices"] == ["North", "South"]
    assert saved["messages"][1]["choices"] == ["North", "South"]
    after = Script("Then I plan for North.")
    _, events, saved = chat(signed_app, after, "North", conversation=conversation)
    assert after.results == ["North"] and events[-1][1]["choices"] == [] and len(saved["messages"]) == 4


def test_conversations_from_before_genkit_still_open(signed_app, settings):
    conversation, _, _ = chat(signed_app, Script("Hello."), "First")
    as_owner(settings, ("UPDATE conversations SET history = $1::jsonb WHERE id = $2",
                        json.dumps([{"kind": "request", "parts": []}]), conversation))
    seen = []

    def play(request):
        seen.extend(p.text for m in request.messages if m.role != "system" for p in m.content)
        return say("Yes.")

    _, events, _ = chat(signed_app, play, "Still there?", conversation=conversation)
    assert events[-1][0] == "answer" and seen == ["First", "Hello.", "Still there?"]


def test_model_key_is_encrypted_and_never_moves(settings, client, monkeypatch):
    from app import chat as module

    seen = []

    async def fake(choice, key):
        seen.append((choice.endpoint, key.get_secret_value() if key else None))

    monkeypatch.setattr(module, "test_connection", fake)
    here = {"provider": "compatible", "model": "m", "endpoint": "https://a.example/v1"}
    saved = client.put("~/model", json={"choice": here, "key": "sk-secret"})
    assert saved.json()["has_key"] and "sk-secret" not in saved.text + client.get("~/model").text
    client.put("~/model", json={"choice": {**here, "model": "other"}})  # same address: the key stays
    client.post("~/model/test", json={"choice": here})
    client.post("~/model/test", json={"choice": {**here, "endpoint": "https://evil.example/v1"}})
    assert seen == [("https://a.example/v1", "sk-secret"), ("https://evil.example/v1", None)]

    import asyncpg

    async def stored():
        connection = await asyncpg.connect(**settings.owner.asyncpg_args())
        try:
            return await connection.fetchval("SELECT secret FROM model_settings")
        finally:
            await connection.close()

    assert b"sk-secret" not in asyncio.run(stored())


NAMES = ["Lars Hansen", "Mette Nielsen", "Freja Berg"]
ASK = ("ask_user", {"question": "Who works?", "choices": ["Read them from Staff", "Number them"], "about": "people"})


def kits(names, start="2027-01-04"):
    """What the assistant once made of "8 workers on 5 stations, 500 kits", made smaller."""
    return ("create_scenario", {"pack": "shift_planning", "data_json": json.dumps({
        "name": "Denmark", "start_date": start, "days": 5, "currency": "EUR",
        "shifts": [{"id": "day", "name": "Day", "start_minute": 480, "duration_minutes": 480, "break_minutes": 30}],
        "stations": [{"id": "s1", "name": "Station 1", "seats": 3}],
        "workers": [{"id": f"w{i}", "name": n, "skills": ["s1"], "hourly_cost_cents": 18500} for i, n in enumerate(names)],
        "kits": [{"id": "k", "name": "Kit", "steps": [{"station_id": "s1", "minutes_per_unit": 18}]}],
        "orders": [{"id": "o", "kit_id": "k", "quantity": 40, "due_day": 4}]})})


def test_people_are_never_made_up(signed_app):
    numbered = [f"Person {i}" for i in range(1, 4)]
    script = Script(kits(NAMES), kits(numbered), ASK)
    conversation, events, saved = chat(signed_app, script, "Plan 3 workers, 40 kits, 18 minutes each")
    assert "Lars Hansen" in script.retries[0] and "do not know who" in script.retries[1]
    assert events[-1][1]["text"] == "Who works?" and saved["scenarios"] == []
    after = Script(kits(numbered, "2025-05-19"), kits(numbered), lambda r: ("update_scenario", {
        "scenario_id": r[1]["scenario_id"], "changes": [{"op": "set", "path": "workers[w0].name", "value": '"Lars Hansen"'}]}),
        lambda r: ("run_plan", {"scenario_id": r[1]["scenario_id"]}), "Done.")
    _, events, saved = chat(signed_app, after, "Number them", conversation=conversation)
    assert "in the past" in after.retries[0] and "Lars Hansen" in after.retries[1]
    assert [s["name"] for s in saved["scenarios"]] == ["Denmark"]
    told = events[-1][1]["assumed"]
    assert "People: Cost per hour" in told and "Shifts" in told and "Orders: Kits" not in told
    assert saved["messages"][-1]["assumed"] == told
    with signed_app() as client:
        [s] = client.get(f"~/conversations/{conversation}/scenarios").json()
        marked = {e["path"] for x in s["assumptions"] for r in x["rows"] for e in r["entries"] if e["assumed"]}
        assert "workers[w0].hourly_cost_cents" in marked and "orders[o].quantity" not in marked
        new = client.post(f"~/scenarios/{s['id']}/changes", json={"changes": [
            {"op": "set", "path": "workers[w0].hourly_cost_cents", "value": "19000"}]}).json()["scenario_id"]
        s = next(x for x in client.get(f"~/conversations/{conversation}/scenarios").json() if x["id"] == new)
        now = {e["path"] for x in s["assumptions"] for r in x["rows"] for e in r["entries"] if e["assumed"]}
        assert marked - now == {"workers[w0].hourly_cost_cents"}  # a person has given it


def test_people_come_from_the_workforce_planner(signed_app, monkeypatch):
    from app import systems

    records = json.loads((Path(__file__).parents[1] / "data" / "shift.json").read_text())["other"]

    async def read(system, datasets, first, last):
        return {k: records[k] for k in datasets}
    monkeypatch.setattr(systems, "read", read)
    with signed_app() as client:
        system = client.post("~/systems", json={"name": "Staff", "kind": "rest_workforce", "secret": "k",
                                                "settings": {"url": "https://hr.example"}}).json()["id"]
    seen = []

    def ask(request):
        seen.append(request.messages[0].content[0].text)
        return use(*ASK)

    conversation, _, _ = chat(signed_app, ask, "Plan 40 kits, 18 minutes each")
    assert '"Staff"' in seen[0] and "Today is" in seen[0]
    area = records["stations"][0]
    fill = lambda r, **kw: ("use_people_from_system", {"scenario_id": r[1]["scenario_id"], "system_id": system, **kw})
    script = Script(kits(["Person 1"]), fill, lambda r: fill(r, stations={area["name"]: "s1"}),
                    lambda r: fill(r, everyone_can_do_everything=True, only=[records["people"][0]["name"]]), "Done.")
    chat(signed_app, script, "Read them from Staff", conversation=conversation)
    assert area["name"] in script.retries[0]  # nobody matches "Station 1": it is told which areas there are
    _, _, trained, one = script.results
    can = {p["name"] for p in records["people"] if area["id"] in p["skills"]}
    assert set(trained["names"]) == can and not [x for x in trained["filled_in_by_you"] if x.startswith("People")]
    assert one["people_used"] == 1
    with signed_app() as client:
        s = client.get(f"~/conversations/{conversation}/scenarios").json()[-1]
        assert s["people_from"]["system"] == "Staff"
