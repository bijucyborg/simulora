"""The assistant with a scripted model: real tools, real database, no AI provider."""
import asyncio
import json
import os

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from app import jobs
from app.db import make_sessions
from app.main import create_app
from packs.load_planning import schema

pytestmark = pytest.mark.skipif(not os.environ.get("TEST_DB_PORT"), reason="no TEST_DB_PORT: needs PostgreSQL")

SMALL = schema.Scenario.model_validate({
    "name": "Small", "start_date": "2027-01-04",
    "cartons": [{"id": "b", "name": "Box", "length_mm": 400, "width_mm": 400, "height_mm": 250, "weight_g": 10000,
                 "max_load_on_top_g": 100000}],
    "orders": [{"id": "o", "carton_id": "b", "quantity": 24, "destination_id": "d", "due_minute": 4000}],
    "containers": [{"id": "20", "name": "20 ft", "length_mm": 5898, "width_mm": 2352, "height_mm": 2393,
                    "max_payload_g": 28000000}],
    "services": [{"id": "s", "name": "Tuesday truck", "mode": "truck", "destination_id": "d", "departs_minute": 2000,
                  "arrives_minute": 3000, "capacity_containers": 5, "cost_cents": {"20": 123400}}],
}).model_dump(mode="json")


class Script:
    """Plays one step per model request. A step sees the results so far and returns a reply or a tool call."""

    def __init__(self, *steps):
        self.steps, self.results, self.retries = list(steps), [], []

    def __call__(self, messages, info):
        for part in messages[-1].parts:
            if isinstance(part, ToolReturnPart) and part.outcome == "success":
                self.results.append(part.content)
            elif "content" in dir(part) and len(messages) > 1:
                self.retries.append(str(part.content))
        step = self.steps.pop(0)
        step = step(self.results) if callable(step) else step
        return ModelResponse(parts=[TextPart(step) if isinstance(step, str) else ToolCallPart(*step)])


@pytest.fixture(autouse=True)
def worker(monkeypatch):
    """Runs a plan as soon as it is queued, instead of a separate process."""
    tasks = []

    async def submit(session, run):
        session.add(run)

        sessions = make_sessions(session.bind)
        run_id = run.id

        async def later():
            await asyncio.sleep(0.3)  # after the commit
            await jobs.run_plan(sessions, run_id)
        tasks.append(asyncio.create_task(later()))

    monkeypatch.setattr(jobs, "submit", submit)


def chat(settings, script, text="Hello", conversation=None):
    with TestClient(create_app(settings, model=FunctionModel(script))) as client:
        if conversation is None:
            client.put("/api/model", json={"choice": {"provider": "compatible", "model": "x",
                                                      "endpoint": "http://localhost:1/v1"}}).raise_for_status()
            conversation = client.post("/api/conversations").json()["id"]
        body = client.post(f"/api/conversations/{conversation}/messages", json={"text": text}).text
        events = [(e.split("\n")[0][7:], json.loads(e.split("\n")[1][6:])) for e in body.strip().split("\n\n")
                  if e.startswith("event")]
        return conversation, events, client.get(f"/api/conversations/{conversation}").json()


def test_plan_what_if_and_compare(settings):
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
    _, events, saved = chat(settings, script, "Plan it")
    assert events[-1] == ("answer", {"text": "It costs 1,234.00 EUR now and 2,468.00 EUR afterwards.",
                                     "unverified_numbers": []})
    assert ("progress", {"text": "Planning “Small”"}) in events
    first, _, changed, _, comparison, pallets, simulation = script.results
    assert changed["copied"] and changed["scenario_id"] != first["scenario_id"]  # planned scenarios stay as they were
    cost = next(r for r in comparison["figures"] if r["figure"] == "Freight cost")
    assert (cost["difference"], cost["difference_percent"]) == ("+1,234.00 EUR", "+100.0%")
    assert pallets[0]["weight_g"] == 265_000 and simulation["settings"]["runs"] == 50
    assert [s["name"] for s in saved["scenarios"]] == ["Small", "Small (changed)"]
    assert saved["title"] == "Plan it" and [m["role"] for m in saved["messages"]] == ["user", "assistant"]


def test_invented_numbers_are_sent_back(settings):
    script = Script("It costs 777 EUR.", "I have not planned anything yet.")
    _, events, _ = chat(settings, script)
    assert events[-1][1]["text"] == "I have not planned anything yet." and "777" in script.retries[0]


def test_stubborn_numbers_are_flagged(settings):
    conversation, events, _ = chat(settings, Script(*["It costs 777 EUR."] * 3))
    assert events[-1][1]["unverified_numbers"] == ["777"]
    # Our own correction named the number. That must not make it count as known in the next message.
    _, events, _ = chat(settings, Script(*["It costs 777 EUR."] * 3), conversation=conversation)
    assert events[-1][1]["unverified_numbers"] == ["777"]


def test_history_carries_over_and_conversations_are_separate(settings):
    script = Script(("create_scenario", {"pack": "load_planning", "data_json": json.dumps(SMALL)}), "Done.")
    first, _, _ = chat(settings, script)
    scenario_id = script.results[0]["scenario_id"]
    again = Script(("inspect_scenario", {"scenario_id": scenario_id, "path": "orders[o].quantity"}), "It is 24.")
    _, events, saved = chat(settings, again, "And?", conversation=first)
    assert again.results == [24] and events[-1][0] == "answer" and len(saved["messages"]) == 4
    other = Script(("inspect_scenario", {"scenario_id": scenario_id}), "I cannot see it.")
    chat(settings, other)
    assert "no such scenario" in other.retries[0]


def test_bad_changes_are_explained_to_the_model(settings):
    script = Script(
        ("create_scenario", {"pack": "load_planning", "data_json": json.dumps(SMALL)}),
        lambda r: ("update_scenario", {"scenario_id": r[0]["scenario_id"], "changes": [
            {"op": "set", "path": "orders[o].destination_id", "value": '"mars"'}]}),
        "That is not possible.")
    chat(settings, script)
    assert "no departure goes" in script.retries[0]


def test_provider_failure_gives_a_clean_message(settings):
    from pydantic_ai.exceptions import ModelHTTPError

    def fail(messages, info):
        raise ModelHTTPError(500, "m", {"key": "sk-secret"})

    _, events, saved = chat(settings, fail)
    assert events[-1][0] == "error" and "sk-secret" not in json.dumps(events) and saved["messages"] == []


def test_model_key_is_encrypted_and_never_moves(settings, client, monkeypatch):
    from app import chat as module

    seen = []

    async def fake(choice, key):
        seen.append((choice.endpoint, key.get_secret_value() if key else None))

    monkeypatch.setattr(module, "test_connection", fake)
    here = {"provider": "compatible", "model": "m", "endpoint": "https://a.example/v1"}
    saved = client.put("/api/model", json={"choice": here, "key": "sk-secret"})
    assert saved.json()["has_key"] and "sk-secret" not in saved.text + client.get("/api/model").text
    client.put("/api/model", json={"choice": {**here, "model": "other"}})  # same address: the key stays
    client.post("/api/model/test", json={"choice": here})
    client.post("/api/model/test", json={"choice": {**here, "endpoint": "https://evil.example/v1"}})
    assert seen == [("https://a.example/v1", "sk-secret"), ("https://evil.example/v1", None)]

    import asyncpg

    async def stored():
        connection = await asyncpg.connect(**settings.asyncpg_args())
        try:
            return await connection.fetchval("SELECT secret FROM model_settings")
        finally:
            await connection.close()

    assert b"sk-secret" not in asyncio.run(stored())
