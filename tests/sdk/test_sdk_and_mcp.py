"""Unit tests for simulora_sdk.SimuloraClient and the MCP JSON-RPC 2.0 stdio server."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "sdk"))

from simulora_sdk import SimuloraClient, SimuloraError
from simulora_sdk.mcp_server import TOOLS, McpServer

WS = "00000000-0000-0000-0000-000000000001"
KEY = "sim_test_secret_token_value"


def _make_client(handler):
    return SimuloraClient("https://plan.example.org", WS, KEY, transport=httpx.MockTransport(handler))


def test_sdk_runs_verifies_repeats_and_streams_chat():
    polls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == f"Bearer {KEY}"
        path = request.url.path
        if path == f"/api/workspaces/{WS}/packs":
            return httpx.Response(200, json=[{"name": "shift_planning", "title": "Shift planning"}])
        if path == f"/api/workspaces/{WS}/demos" and request.method == "POST":
            return httpx.Response(201, json={"conversation_id": "conv-1", "scenario_id": "scen-1"})
        if path == f"/api/workspaces/{WS}/conversations/conv-1/scenarios":
            return httpx.Response(200, json=[{"id": "scen-1", "run": {"id": "run-1", "status": "queued"}}])
        if path == f"/api/workspaces/{WS}/runs/run-1":
            polls["n"] += 1
            if polls["n"] == 1:
                return httpx.Response(200, json={"id": "run-1", "pack": "shift_planning", "status": "running", "result": None})
            return httpx.Response(200, json={
                "id": "run-1", "pack": "shift_planning", "status": "succeeded",
                "result": {"figures": [{"label": "Labour cost", "text": "€1,200"}],
                           "method": {"fingerprints": {"input": "aaa", "result": "bbb", "code": "ccc"}, "repeatable": True}},
            })
        if path == f"/api/workspaces/{WS}/runs/run-1/check":
            return httpx.Response(200, json={"broken": 0, "same": True, "runs": 200, "rules": []})
        if path == f"/api/workspaces/{WS}/runs/run-1/repeat":
            return httpx.Response(202, json={"run_id": "run-2"})
        if path == f"/api/workspaces/{WS}/runs/run-2":
            return httpx.Response(200, json={
                "id": "run-2", "pack": "shift_planning", "status": "succeeded",
                "result": {"method": {"fingerprints": {"input": "aaa", "result": "bbb", "code": "ccc"}}},
            })
        if path == f"/api/workspaces/{WS}/conversations/conv-1/messages":
            sse = (
                'event: progress\ndata: {"text": "Running OR-Tools"}\n\n'
                'event: answer\ndata: {"text": "Every order finishes on time.", "assumed": ["break=30m"], "unverified_numbers": []}\n\n'
            )
            return httpx.Response(200, content=sse.encode(), headers={"content-type": "text/event-stream"})
        if path == f"/api/workspaces/{WS}/files":
            assert request.url.params["name"] == "team.csv"
            return httpx.Response(201, json={"id": "sys-1", "name": "team.csv"})
        return httpx.Response(404, json={"detail": f"Unhandled {path}"})

    with _make_client(handler) as client:
        assert client.list_packs()[0]["name"] == "shift_planning"
        demo = client.start_demo("shift_planning", poll_interval=0)
        assert demo["ui_url"] == f"https://plan.example.org/#/w/{WS}/c/conv-1"
        assert demo["run"]["status"] == "succeeded"
        assert client.verify_plan("run-1")["broken"] == 0
        repeat = client.repeat_plan("run-1", poll_interval=0)
        assert repeat["identical"] is True
        reply = client.ask("Can we make Friday?", conversation_id="conv-1")
        assert reply.text == "Every order finishes on time."
        assert reply.steps == ["Running OR-Tools"]
        assert reply.assumed == ["break=30m"]
        assert client.upload_file(b"name,rate\nAna,20\n", "team.csv")["name"] == "team.csv"


def test_mcp_server_jsonrpc_protocol_and_errors():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/api/workspaces/{WS}/packs":
            return httpx.Response(200, json=[{"name": "shift_planning"}, {"name": "load_planning"}])
        if request.url.path == f"/api/workspaces/{WS}/compare":
            return httpx.Response(200, json={"first": "Base", "second": "Plus 1", "figures": []})
        return httpx.Response(403, json={"detail": "This API key (viewer) does not allow this."})

    with _make_client(handler) as client:
        server = McpServer(client)
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "simulora_list_packs", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {
                "name": "simulora_compare_scenarios", "arguments": {"first_scenario_id": "a", "second_scenario_id": "b"}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "simulora_run_demo", "arguments": {"pack": "shift_planning"}}},
            {"jsonrpc": "2.0", "id": 6, "method": "unknown/method"},
        ]
        stdin = io.StringIO("\n".join(json.dumps(r) for r in requests) + "\n")
        stdout = io.StringIO()
        server.serve(stdin, stdout)
        responses = [json.loads(line) for line in stdout.getvalue().splitlines()]

    assert len(responses) == 6  # notification produces no response
    assert responses[0]["result"]["serverInfo"]["name"] == "simulora-mcp"
    assert len(responses[1]["result"]["tools"]) == len(TOOLS) == 10
    packs_payload = json.loads(responses[2]["result"]["content"][0]["text"])
    assert len(packs_payload["packs"]) == 2 and responses[2]["result"]["isError"] is False
    cmp_payload = json.loads(responses[3]["result"]["content"][0]["text"])
    assert cmp_payload["first"] == "Base"
    assert responses[4]["result"]["isError"] is True
    assert "viewer" in responses[4]["result"]["content"][0]["text"]
    assert responses[5]["error"]["code"] == -32601


def test_sdk_error_surfaces_api_detail():
    with _make_client(lambda _: httpx.Response(401, json={"detail": "Invalid API key"})) as client:
        with pytest.raises(SimuloraError, match="Invalid API key") as err:
            client.list_packs()
        assert err.value.status_code == 401
