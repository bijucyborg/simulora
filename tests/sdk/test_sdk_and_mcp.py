"""Unit and CLI subprocess tests for simulora_sdk.SimuloraClient and the MCP JSON-RPC 2.0 stdio server."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import threading
import tomllib
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SDK_ROOT = REPO_ROOT / "sdk"
sys.path.insert(0, str(SDK_ROOT))

from simulora_sdk import SimuloraClient, SimuloraError
from simulora_sdk.mcp_server import SUPPORTED_PROTOCOL, TOOLS, McpServer

WS = "00000000-0000-0000-0000-000000000001"
KEY = "sim_test_secret_token_value"


def _make_client(handler):
    return SimuloraClient("https://plan.example.org", WS, KEY, transport=httpx.MockTransport(handler))


def _succeeded_run(run_id: str, pack: str = "shift_planning", result_fp: str = "bbb") -> dict[str, Any]:
    return {
        "id": run_id,
        "pack": pack,
        "status": "succeeded",
        "error": None,
        "result": {
            "figures": [{"label": "Labour cost", "text": "€1,200"}],
            "reliability": {"on_time_rate": 0.85, "runs": 200},
            "method": {
                "fingerprints": {"input": "aaa", "result": result_fp, "code": "ccc"},
                "repeatable": True,
                "tests": [{"name": "zero_disruption", "passed": True}],
            },
        },
    }


def _full_api_handler(polls: dict[str, int] | None = None):
    """MockTransport handler implementing every workspace endpoint used by the SDK and all 10 MCP tools."""
    counts = polls if polls is not None else {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == f"Bearer {KEY}"
        path = request.url.path
        method = request.method
        if path == "/health/ready" and method == "GET":
            return httpx.Response(200, json={"status": "ready"})
        if path == f"/api/workspaces/{WS}/packs" and method == "GET":
            return httpx.Response(200, json=[
                {"name": "shift_planning", "title": "Shift planning"},
                {"name": "load_planning", "title": "Load planning"},
            ])
        if path == f"/api/workspaces/{WS}/conversations" and method == "GET":
            return httpx.Response(200, json=[{"id": "conv-1", "title": "Friday shift check"}])
        if path == f"/api/workspaces/{WS}/conversations" and method == "POST":
            return httpx.Response(201, json={"id": "conv-new"})
        if path == f"/api/workspaces/{WS}/conversations/conv-1" and method == "GET":
            return httpx.Response(200, json={"id": "conv-1", "title": "Friday shift check", "messages": []})
        if path == f"/api/workspaces/{WS}/systems" and method == "GET":
            return httpx.Response(200, json=[{"id": "sys-odoo", "name": "Example ERP", "kind": "odoo"}])
        if path == f"/api/workspaces/{WS}/demos" and method == "POST":
            body = json.loads(request.content)
            return httpx.Response(201, json={
                "conversation_id": "conv-1",
                "scenario_id": f"scen-{body['pack']}",
            })
        if path == f"/api/workspaces/{WS}/conversations/conv-1/scenarios" and method == "GET":
            return httpx.Response(200, json=[{"id": "scen-1", "run": {"id": "run-1", "status": "queued"}}])
        if path == f"/api/workspaces/{WS}/runs" and method == "POST":
            body = json.loads(request.content)
            run_id = "run-custom" if "scenario" in body else "run-default"
            return httpx.Response(202, json={"id": run_id, "pack": body["pack"], "status": "queued"})
        if path == f"/api/workspaces/{WS}/runs/run-1" and method == "GET":
            counts["run-1"] = counts.get("run-1", 0) + 1
            if counts["run-1"] == 1:
                return httpx.Response(200, json={
                    "id": "run-1", "pack": "shift_planning", "status": "running", "result": None,
                })
            return httpx.Response(200, json=_succeeded_run("run-1"))
        if path == f"/api/workspaces/{WS}/runs/run-custom" and method == "GET":
            return httpx.Response(200, json=_succeeded_run("run-custom", pack="load_planning"))
        if path == f"/api/workspaces/{WS}/runs/run-default" and method == "GET":
            return httpx.Response(200, json=_succeeded_run("run-default", pack="process_simulation"))
        if path == f"/api/workspaces/{WS}/runs/run-1/check" and method == "POST":
            return httpx.Response(200, json={"broken": 0, "same": True, "runs": 200, "rules": []})
        if path == f"/api/workspaces/{WS}/runs/run-1/repeat" and method == "POST":
            return httpx.Response(202, json={"run_id": "run-2"})
        if path == f"/api/workspaces/{WS}/runs/run-2" and method == "GET":
            return httpx.Response(200, json=_succeeded_run("run-2"))
        if path == f"/api/workspaces/{WS}/compare" and method == "GET":
            assert request.url.params["first"] == "scen-a"
            assert request.url.params["second"] == "scen-b"
            return httpx.Response(200, json={"first": "Base", "second": "Plus 1", "figures": []})
        if path in (
            f"/api/workspaces/{WS}/conversations/conv-1/messages",
            f"/api/workspaces/{WS}/conversations/conv-new/messages",
        ) and method == "POST":
            sse = (
                ": still working\n\n"
                'event: progress\ndata: {"text": "Running OR-Tools"}\n\n'
                'event: answer\ndata: {"text": "Every order finishes on time.", '
                '"assumed": ["break=30m"], "unverified_numbers": []}\n\n'
            )
            return httpx.Response(200, content=sse.encode(), headers={"content-type": "text/event-stream"})
        if path == f"/api/workspaces/{WS}/files" and method == "POST":
            return httpx.Response(201, json={"id": "sys-1", "name": request.url.params["name"]})
        return httpx.Response(404, json={"detail": f"Unhandled {method} {path}"})

    return handler


def test_sdk_runs_verifies_repeats_and_streams_chat(tmp_path: Path):
    polls: dict[str, int] = {}
    csv_file = tmp_path / "orders.csv"
    csv_file.write_text("order,qty\nA,10\n", encoding="utf-8")

    with _make_client(_full_api_handler(polls)) as client:
        assert client.health()["status"] == "ready"
        assert client.list_packs()[0]["name"] == "shift_planning"
        assert client.list_conversations()[0]["id"] == "conv-1"
        assert client.get_conversation("conv-1")["title"] == "Friday shift check"
        assert client.list_systems()[0]["kind"] == "odoo"

        demo = client.start_demo("shift_planning", poll_interval=0)
        assert demo["ui_url"] == f"https://plan.example.org/#/w/{WS}/c/conv-1"
        assert demo["run"]["status"] == "succeeded"
        assert polls["run-1"] == 2

        custom = client.run_scenario("load_planning", {"name": "Week 1"}, poll_interval=0)
        assert custom["id"] == "run-custom"
        queued = client.run_scenario("process_simulation", wait=False)
        assert queued["status"] == "queued"

        assert client.verify_plan("run-1")["broken"] == 0
        repeat = client.repeat_plan("run-1", poll_interval=0)
        assert repeat["identical"] is True
        async_repeat = client.repeat_plan("run-1", wait=False)
        assert async_repeat == {"original_run_id": "run-1", "repeat_run_id": "run-2"}

        reply = client.ask("Can we make Friday?", conversation_id="conv-1")
        assert reply.text == "Every order finishes on time."
        assert reply.steps == ["Running OR-Tools"]
        assert reply.assumed == ["break=30m"]
        assert reply.ui_url == f"https://plan.example.org/#/w/{WS}/c/conv-1"

        new_reply = client.ask("Start fresh")
        assert new_reply.conversation_id == "conv-new"

        assert client.upload_file(b"name,rate\nAna,20\n", "team.csv")["name"] == "team.csv"
        assert client.upload_file(csv_file)["name"] == "orders.csv"


def test_sdk_errors_and_env_validation(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("SIMULORA_WORKSPACE_ID", raising=False)
    monkeypatch.delenv("SIMULORA_API_KEY", raising=False)
    with pytest.raises(ValueError, match="SIMULORA_WORKSPACE_ID"):
        SimuloraClient.from_env()

    monkeypatch.setenv("SIMULORA_URL", "http://127.0.0.1:8080/")
    monkeypatch.setenv("SIMULORA_WORKSPACE_ID", WS)
    monkeypatch.setenv("SIMULORA_API_KEY", KEY)
    with SimuloraClient.from_env() as env_client:
        assert env_client.url == "http://127.0.0.1:8080"
        assert env_client.workspace_id == WS

    with _make_client(lambda _: httpx.Response(401, json={"detail": "Invalid API key"})) as client:
        with pytest.raises(SimuloraError, match="Invalid API key") as err:
            client.list_packs()
        assert err.value.status_code == 401
        with pytest.raises(ValueError, match="filename is required"):
            client.upload_file(b"a,b\n1,2\n")

    with _make_client(lambda _: httpx.Response(502, text="Bad Gateway")) as client:
        with pytest.raises(SimuloraError, match="Bad Gateway") as err:
            client.health()
        assert err.value.status_code == 502

    def edge_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/runs/run-failed"):
            return httpx.Response(200, json={"id": "run-failed", "status": "failed", "error": "Infeasible"})
        if path.endswith("/runs/run-slow"):
            return httpx.Response(200, json={"id": "run-slow", "status": "running"})
        if path.endswith("/conversations/conv-err/messages"):
            sse = 'event: error\ndata: {"text": "No AI model configured"}\n\n'
            return httpx.Response(200, content=sse.encode(), headers={"content-type": "text/event-stream"})
        if path.endswith("/conversations/conv-empty/messages"):
            sse = 'event: progress\ndata: {"text": "Thinking"}\n\n'
            return httpx.Response(200, content=sse.encode(), headers={"content-type": "text/event-stream"})
        return httpx.Response(404)

    with _make_client(edge_handler) as client:
        with pytest.raises(SimuloraError, match="Infeasible"):
            client.wait_for_run("run-failed", poll_interval=0)
        with pytest.raises(TimeoutError, match="did not finish"):
            client.wait_for_run("run-slow", timeout=0, poll_interval=0)
        with pytest.raises(SimuloraError, match="No AI model configured"):
            client.ask("hello", conversation_id="conv-err")
        with pytest.raises(SimuloraError, match="without an answer"):
            client.ask("hello", conversation_id="conv-empty")


def _run_mcp_session(client: SimuloraClient, lines: list[str]) -> list[dict[str, Any]]:
    server = McpServer(client)
    stdin = io.StringIO("\n".join(lines) + "\n")
    stdout = io.StringIO()
    server.serve(stdin, stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines()]


def test_mcp_server_covers_all_ten_tools():
    # Pre-seed poll count so run-1 succeeds immediately without sleeping 1.5s inside McpServer.
    polls = {"run-1": 1}
    tool_calls: list[tuple[str, dict[str, Any]]] = [
        ("simulora_list_packs", {}),
        ("simulora_list_conversations", {}),
        ("simulora_list_systems", {}),
        ("simulora_run_demo", {"pack": "shift_planning", "wait": True}),
        ("simulora_run_demo", {"pack": "load_planning", "wait": False}),
        ("simulora_run_scenario", {"pack": "load_planning", "scenario": {"name": "Custom"}, "wait": True}),
        ("simulora_run_scenario", {"pack": "process_simulation", "wait": False}),
        ("simulora_get_run", {"run_id": "run-1"}),
        ("simulora_verify_plan", {"run_id": "run-1"}),
        ("simulora_repeat_plan", {"run_id": "run-1", "wait": True}),
        ("simulora_repeat_plan", {"run_id": "run-1", "wait": False}),
        ("simulora_compare_scenarios", {"first_scenario_id": "scen-a", "second_scenario_id": "scen-b"}),
        ("simulora_ask", {"text": "Can we make Friday?"}),
        ("simulora_ask", {"text": "What if one person is sick?", "conversation_id": "conv-1"}),
    ]

    # Guard against future tools being added to TOOLS without test coverage.
    assert {name for name, _ in tool_calls} == {tool["name"] for tool in TOOLS}
    for tool in TOOLS:
        assert tool["description"]
        assert tool["inputSchema"]["type"] == "object"
        assert tool["inputSchema"]["additionalProperties"] is False

    requests: list[dict[str, Any]] = [
        {"jsonrpc": "2.0", "id": "init", "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": "ping", "method": "ping"},
        {"jsonrpc": "2.0", "id": "list", "method": "tools/list"},
    ]
    for idx, (name, args) in enumerate(tool_calls, start=1):
        requests.append({
            "jsonrpc": "2.0",
            "id": idx,
            "method": "tools/call",
            "params": {"name": name, "arguments": args},
        })

    with _make_client(_full_api_handler(polls)) as client:
        responses = _run_mcp_session(client, [json.dumps(r) for r in requests])

    assert len(responses) == len(requests) - 1  # notification produces no response
    by_id = {r["id"]: r for r in responses}
    assert by_id["init"]["result"]["serverInfo"]["name"] == "simulora-mcp"
    assert by_id["ping"]["result"] == {}
    assert len(by_id["list"]["result"]["tools"]) == len(TOOLS) == 10

    def payload(req_id: int) -> dict[str, Any]:
        result = by_id[req_id]["result"]
        assert result["isError"] is False, result
        return json.loads(result["content"][0]["text"])

    assert len(payload(1)["packs"]) == 2
    assert payload(2)["conversations"][0]["id"] == "conv-1"
    assert payload(3)["systems"][0]["kind"] == "odoo"
    assert payload(3)["ui_url"].endswith(f"/#/w/{WS}/systems")
    assert payload(4)["run"]["fingerprints"]["result"] == "bbb"
    assert payload(4)["run"]["repeatable"] is True
    assert "run" not in payload(5) and payload(5)["scenario_id"] == "scen-load_planning"
    assert payload(6)["run"]["id"] == "run-custom"
    assert payload(7)["run"]["status"] == "queued"
    assert payload(8)["run"]["figures"][0]["text"] == "€1,200"
    assert payload(9)["verification"]["broken"] == 0
    assert payload(10)["identical"] is True
    assert payload(11)["repeat_run_id"] == "run-2"
    assert payload(12)["first"] == "Base"
    assert payload(13)["conversation_id"] == "conv-new"
    assert payload(14)["conversation_id"] == "conv-1"
    assert payload(14)["assumed"] == ["break=30m"]


def test_mcp_server_jsonrpc_protocol_and_errors():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/api/workspaces/{WS}/runs":
            return httpx.Response(202, json={"id": "run-fail", "status": "queued"})
        if request.url.path == f"/api/workspaces/{WS}/runs/run-fail":
            return httpx.Response(200, json={"id": "run-fail", "status": "failed", "error": "No capacity"})
        if request.url.path == f"/api/workspaces/{WS}/conversations/conv-1/messages":
            sse = 'event: error\ndata: {"text": "Model rate limited"}\n\n'
            return httpx.Response(200, content=sse.encode(), headers={"content-type": "text/event-stream"})
        return httpx.Response(403, json={"detail": "This API key (viewer) does not allow this."})

    lines = [
        "",  # blank lines should be ignored
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}),  # omitted protocolVersion
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                    "params": {"name": "simulora_run_demo", "arguments": {"pack": "shift_planning"}}}),
        json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                    "params": {"name": "simulora_does_not_exist", "arguments": {}}}),
        json.dumps({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                    "params": {"name": "simulora_get_run", "arguments": {}}}),
        json.dumps({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                    "params": {"name": "simulora_run_scenario", "arguments": {"pack": "shift_planning"}}}),
        json.dumps({"jsonrpc": "2.0", "id": 6, "method": "tools/call",
                    "params": {"name": "simulora_ask", "arguments": {"text": "Hi", "conversation_id": "conv-1"}}}),
        json.dumps({"jsonrpc": "2.0", "id": 7, "method": "unknown/method"}),
        "{not valid json",
    ]

    with _make_client(handler) as client:
        responses = _run_mcp_session(client, lines)

    assert len(responses) == 8
    assert responses[0]["result"]["protocolVersion"] == SUPPORTED_PROTOCOL
    assert responses[1]["result"]["isError"] is True
    assert "viewer" in responses[1]["result"]["content"][0]["text"]
    assert responses[2]["result"]["isError"] is True
    assert "Unknown tool" in responses[2]["result"]["content"][0]["text"]
    assert responses[3]["result"]["isError"] is True
    assert "run_id" in responses[3]["result"]["content"][0]["text"]
    assert responses[4]["result"]["isError"] is True
    assert "No capacity" in responses[4]["result"]["content"][0]["text"]
    assert responses[5]["result"]["isError"] is True
    assert "Model rate limited" in responses[5]["result"]["content"][0]["text"]
    assert responses[6]["error"]["code"] == -32601
    assert responses[7]["error"]["code"] == -32700
    assert responses[7]["id"] is None


@contextmanager
def _local_simulora_server():
    """Spin up a real loopback HTTP/SSE server mimicking Simulora's API for CLI subprocess tests."""
    seen: list[tuple[str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return  # keep test output clean

        def _send_json(self, status: int, body: Any) -> None:
            raw = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _check_auth(self) -> bool:
            if self.headers.get("Authorization") != f"Bearer {KEY}":
                self._send_json(401, {"detail": "Invalid API key"})
                return False
            return True

        def _dispatch(self, method: str) -> None:
            if not self._check_auth():
                return
            parsed = urlparse(self.path)
            path = parsed.path
            query = parse_qs(parsed.query)
            length = int(self.headers.get("Content-Length") or 0)
            raw_body = self.rfile.read(length) if length else b""
            body = json.loads(raw_body) if raw_body else {}
            seen.append((method, path))

            if path == f"/api/workspaces/{WS}/packs" and method == "GET":
                return self._send_json(200, [{"name": "shift_planning"}, {"name": "load_planning"}])
            if path == f"/api/workspaces/{WS}/conversations" and method == "GET":
                return self._send_json(200, [{"id": "conv-live", "title": "Live shift check"}])
            if path == f"/api/workspaces/{WS}/conversations" and method == "POST":
                return self._send_json(201, {"id": "conv-created"})
            if path == f"/api/workspaces/{WS}/systems" and method == "GET":
                return self._send_json(200, [{"id": "sys-1", "name": "ERP", "kind": "odoo"}])
            if path == f"/api/workspaces/{WS}/demos" and method == "POST":
                return self._send_json(201, {"conversation_id": "conv-live", "scenario_id": "scen-live"})
            if path == f"/api/workspaces/{WS}/conversations/conv-live/scenarios" and method == "GET":
                return self._send_json(200, [{"id": "scen-live", "run": {"id": "run-live", "status": "succeeded"}}])
            if path == f"/api/workspaces/{WS}/runs" and method == "POST":
                return self._send_json(202, {"id": "run-scen", "pack": body["pack"], "status": "queued"})
            if path == f"/api/workspaces/{WS}/runs/run-live" and method == "GET":
                return self._send_json(200, _succeeded_run("run-live"))
            if path == f"/api/workspaces/{WS}/runs/run-scen" and method == "GET":
                return self._send_json(200, _succeeded_run("run-scen", pack="load_planning"))
            if path == f"/api/workspaces/{WS}/runs/run-live/check" and method == "POST":
                return self._send_json(200, {"broken": 0, "same": True, "runs": 200})
            if path == f"/api/workspaces/{WS}/runs/run-live/repeat" and method == "POST":
                return self._send_json(202, {"run_id": "run-live-2"})
            if path == f"/api/workspaces/{WS}/runs/run-live-2" and method == "GET":
                return self._send_json(200, _succeeded_run("run-live-2"))
            if path == f"/api/workspaces/{WS}/compare" and method == "GET":
                return self._send_json(200, {
                    "first": query["first"][0], "second": query["second"][0], "figures": [],
                })
            if path == f"/api/workspaces/{WS}/conversations/conv-created/messages" and method == "POST":
                sse = (
                    b'event: progress\ndata: {"text": "Checking live stock"}\n\n'
                    b'event: answer\ndata: {"text": "All 400 kits finish by Friday.", '
                    b'"assumed": [], "unverified_numbers": []}\n\n'
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(sse)))
                self.end_headers()
                self.wfile.write(sse)
                return
            self._send_json(404, {"detail": f"Unhandled {method} {path}"})

        def do_GET(self) -> None:
            self._dispatch("GET")

        def do_POST(self) -> None:
            self._dispatch("POST")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        yield f"http://{host}:{port}", seen
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _subprocess_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("SIMULORA_")}
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{SDK_ROOT}{os.pathsep}{existing}" if existing else str(SDK_ROOT)
    if extra:
        env.update(extra)
    return env


def test_sdk_pyproject_declares_simulora_mcp_entrypoint():
    meta = tomllib.loads((SDK_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert meta["project"]["scripts"]["simulora-mcp"] == "simulora_sdk.mcp_server:main"


def test_mcp_cli_subprocess_missing_env_exits_with_code_2():
    proc = subprocess.run(
        [sys.executable, "-m", "simulora_sdk.mcp_server"],
        input="",
        capture_output=True,
        text=True,
        env=_subprocess_env(),
        timeout=15,
        check=False,
    )
    assert proc.returncode == 2
    assert proc.stdout == ""
    assert "simulora-mcp configuration error" in proc.stderr


def test_mcp_cli_subprocess_interactive_stdio_all_tools():
    """Spawn the real MCP CLI subprocess and exchange live JSON-RPC messages line-by-line over stdio."""
    with _local_simulora_server() as (base_url, seen):
        env = _subprocess_env({
            "SIMULORA_URL": base_url,
            "SIMULORA_WORKSPACE_ID": WS,
            "SIMULORA_API_KEY": KEY,
        })
        proc = subprocess.Popen(
            [sys.executable, "-m", "simulora_sdk.mcp_server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None

        def rpc(message: dict[str, Any]) -> dict[str, Any]:
            proc.stdin.write(json.dumps(message) + "\n")
            proc.stdin.flush()
            line = proc.stdout.readline()
            assert line, f"MCP subprocess exited early with stderr: {proc.stderr.read()}"
            return json.loads(line)

        try:
            init = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2025-03-26"}})
            assert init["result"]["serverInfo"]["name"] == "simulora-mcp"

            # Notification must not block or produce a response line.
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
            proc.stdin.flush()

            assert rpc({"jsonrpc": "2.0", "id": 2, "method": "ping"})["result"] == {}
            listed = rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
            assert len(listed["result"]["tools"]) == 10

            calls: list[tuple[str, dict[str, Any]]] = [
                ("simulora_list_packs", {}),
                ("simulora_list_conversations", {}),
                ("simulora_list_systems", {}),
                ("simulora_run_demo", {"pack": "shift_planning", "wait": True}),
                ("simulora_run_scenario", {"pack": "load_planning", "scenario": {"name": "Live"}, "wait": True}),
                ("simulora_get_run", {"run_id": "run-live"}),
                ("simulora_verify_plan", {"run_id": "run-live"}),
                ("simulora_repeat_plan", {"run_id": "run-live", "wait": True}),
                ("simulora_compare_scenarios", {"first_scenario_id": "a", "second_scenario_id": "b"}),
                ("simulora_ask", {"text": "Can we finish 400 kits by Friday?"}),
            ]
            assert {name for name, _ in calls} == {t["name"] for t in TOOLS}

            results: dict[str, dict[str, Any]] = {}
            for req_id, (tool_name, args) in enumerate(calls, start=10):
                reply = rpc({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "method": "tools/call",
                    "params": {"name": tool_name, "arguments": args},
                })
                assert reply["id"] == req_id
                assert reply["result"]["isError"] is False, reply
                results[tool_name] = json.loads(reply["result"]["content"][0]["text"])

            assert len(results["simulora_list_packs"]["packs"]) == 2
            assert results["simulora_list_conversations"]["conversations"][0]["id"] == "conv-live"
            assert results["simulora_list_systems"]["systems"][0]["kind"] == "odoo"
            assert results["simulora_run_demo"]["run"]["id"] == "run-live"
            assert results["simulora_run_scenario"]["run"]["id"] == "run-scen"
            assert results["simulora_get_run"]["run"]["fingerprints"]["result"] == "bbb"
            assert results["simulora_verify_plan"]["verification"]["broken"] == 0
            assert results["simulora_repeat_plan"]["identical"] is True
            assert results["simulora_compare_scenarios"]["first"] == "a"
            assert "400 kits" in results["simulora_ask"]["text"]
            assert results["simulora_ask"]["steps"] == ["Checking live stock"]

            # Malformed JSON over live stdio returns JSON-RPC parse error and keeps serving.
            proc.stdin.write("not-json\n")
            proc.stdin.flush()
            parse_err = json.loads(proc.stdout.readline())
            assert parse_err["error"]["code"] == -32700

            # Still responsive after parse error.
            assert rpc({"jsonrpc": "2.0", "id": 99, "method": "ping"})["result"] == {}

            proc.stdin.close()
            stderr = proc.stderr.read()
            assert proc.wait(timeout=10) == 0
            assert stderr == ""
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)

    hit_paths = {path for _, path in seen}
    assert f"/api/workspaces/{WS}/packs" in hit_paths
    assert f"/api/workspaces/{WS}/demos" in hit_paths
    assert f"/api/workspaces/{WS}/runs" in hit_paths
    assert f"/api/workspaces/{WS}/runs/run-live/check" in hit_paths
    assert f"/api/workspaces/{WS}/runs/run-live/repeat" in hit_paths
    assert f"/api/workspaces/{WS}/compare" in hit_paths
    assert f"/api/workspaces/{WS}/conversations/conv-created/messages" in hit_paths
