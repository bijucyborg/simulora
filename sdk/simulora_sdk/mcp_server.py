"""Official Model Context Protocol (MCP) stdio server for Simulora.

Exposes Simulora's verified Google OR-Tools + SimPy planning, simulation, comparison,
and cryptographic verification capabilities to any MCP-compatible AI agent.

Configure with environment variables:
    SIMULORA_URL=http://localhost:8080
    SIMULORA_WORKSPACE_ID=<workspace-uuid>
    SIMULORA_API_KEY=sim_...
"""
from __future__ import annotations

import json
import sys
from dataclasses import asdict
from typing import Any, TextIO

from . import __version__
from .client import SimuloraClient, SimuloraError

SUPPORTED_PROTOCOL = "2025-03-26"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "simulora_list_packs",
        "description": "List available Simulora planning packs (e.g. shift_planning, load_planning) and their capabilities.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "simulora_list_conversations",
        "description": "List planning conversations in the configured Simulora workspace.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "simulora_list_systems",
        "description": "List connected read-only business systems (Odoo, PostgreSQL, SQL Server, REST, OData) and uploaded files.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "simulora_run_demo",
        "description": (
            "Create and solve a worked example plan ('shift_planning' or 'load_planning') using OR-Tools + SimPy "
            "and independent verification. Needs no AI model on the server and returns a clickable Simulora UI link."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "pack": {"type": "string", "enum": ["shift_planning", "load_planning", "process_simulation"]},
                "wait": {"type": "boolean", "default": True, "description": "Wait for OR-Tools + SimPy to finish."},
                "timeout_seconds": {"type": "number", "default": 300},
            },
            "required": ["pack"],
            "additionalProperties": False,
        },
    },
    {
        "name": "simulora_run_scenario",
        "description": (
            "Submit a full typed scenario to Simulora's deterministic OR-Tools + SimPy worker and independent verifier. "
            "Omit 'scenario' to run the pack's default scenario."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "pack": {"type": "string", "enum": ["shift_planning", "load_planning", "process_simulation"]},
                "scenario": {"type": "object", "description": "Typed scenario JSON matching the pack schema."},
                "wait": {"type": "boolean", "default": True},
                "timeout_seconds": {"type": "number", "default": 300},
            },
            "required": ["pack"],
            "additionalProperties": False,
        },
    },
    {
        "name": "simulora_get_run",
        "description": "Fetch the status, verified figures, SimPy reliability metrics, and SHA-256 fingerprints of a planning run.",
        "inputSchema": {
            "type": "object",
            "properties": {"run_id": {"type": "string"}},
            "required": ["run_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "simulora_verify_plan",
        "description": (
            "Run Simulora's independent zero-shared-code rule verifier and SimPy replay on a finished plan "
            "to confirm zero broken rules and identical simulation results."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"run_id": {"type": "string"}},
            "required": ["run_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "simulora_repeat_plan",
        "description": (
            "Re-solve a finished plan from its saved input alone and compare SHA-256 fingerprints "
            "to prove deterministic repeatability."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_id": {"type": "string"},
                "wait": {"type": "boolean", "default": True},
                "timeout_seconds": {"type": "number", "default": 300},
            },
            "required": ["run_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "simulora_compare_scenarios",
        "description": "Compare two scenario versions side by side (cost, on-time probability, throughput differences).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "first_scenario_id": {"type": "string"},
                "second_scenario_id": {"type": "string"},
            },
            "required": ["first_scenario_id", "second_scenario_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "simulora_ask",
        "description": (
            "Ask Simulora's zero-hallucination operations assistant a plain-language question (e.g. what-if staffing, "
            "load planning, or reading connected systems). Returns grounded text, flagged assumptions, and a UI deep link."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Plain-language operations question or what-if change."},
                "conversation_id": {"type": "string", "description": "Optional existing conversation UUID to continue."},
            },
            "required": ["text"],
            "additionalProperties": False,
        },
    },
]


def _summarize_run(run: dict[str, Any]) -> dict[str, Any]:
    """Keep MCP tool responses compact and readable while preserving every verified figure and fingerprint."""
    result = run.get("result") or {}
    method = result.get("method") or {}
    return {
        "id": run.get("id"),
        "pack": run.get("pack"),
        "status": run.get("status"),
        "error": run.get("error"),
        "figures": result.get("figures"),
        "reliability": result.get("reliability"),
        "fingerprints": method.get("fingerprints"),
        "repeatable": method.get("repeatable"),
        "tests": method.get("tests"),
    }


def dispatch_tool(client: SimuloraClient, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "simulora_list_packs":
        return {"packs": client.list_packs(), "ui_url": client.ui_url()}
    if name == "simulora_list_conversations":
        return {"conversations": client.list_conversations(), "ui_url": client.ui_url()}
    if name == "simulora_list_systems":
        return {"systems": client.list_systems(), "ui_url": f"{client.url}/#/w/{client.workspace_id}/systems"}
    if name == "simulora_run_demo":
        out = client.start_demo(
            arguments["pack"],
            wait=bool(arguments.get("wait", True)),
            timeout=float(arguments.get("timeout_seconds", 300)),
        )
        if "run" in out:
            out["run"] = _summarize_run(out["run"])
        return out
    if name == "simulora_run_scenario":
        run = client.run_scenario(
            arguments["pack"],
            arguments.get("scenario"),
            wait=bool(arguments.get("wait", True)),
            timeout=float(arguments.get("timeout_seconds", 300)),
        )
        return {"run": _summarize_run(run), "ui_url": client.ui_url()}
    if name == "simulora_get_run":
        return {"run": _summarize_run(client.get_run(arguments["run_id"])), "ui_url": client.ui_url()}
    if name == "simulora_verify_plan":
        return {"verification": client.verify_plan(arguments["run_id"])}
    if name == "simulora_repeat_plan":
        return client.repeat_plan(
            arguments["run_id"],
            wait=bool(arguments.get("wait", True)),
            timeout=float(arguments.get("timeout_seconds", 300)),
        )
    if name == "simulora_compare_scenarios":
        return client.compare_scenarios(arguments["first_scenario_id"], arguments["second_scenario_id"])
    if name == "simulora_ask":
        reply = client.ask(arguments["text"], conversation_id=arguments.get("conversation_id"))
        return asdict(reply)
    raise ValueError(f"Unknown tool: {name}")


class McpServer:
    """Line-delimited JSON-RPC 2.0 MCP server over stdio."""

    def __init__(self, client: SimuloraClient) -> None:
        self.client = client

    def handle(self, message: dict[str, Any]) -> dict[str, Any] | None:
        msg_id = message.get("id")
        method = message.get("method")
        params = message.get("params") or {}

        # Notifications have no id and require no response.
        if msg_id is None:
            return None

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": params.get("protocolVersion") or SUPPORTED_PROTOCOL,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "simulora-mcp", "version": __version__},
                    "instructions": (
                        "Use Simulora tools for mathematically optimized, SimPy-simulated, independently verified "
                        "operations plans. Never invent numbers; report Simulora's verified figures and UI links."
                    ),
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
        if method == "tools/call":
            tool_name = params.get("name", "")
            arguments = params.get("arguments") or {}
            try:
                data = dispatch_tool(self.client, tool_name, arguments)
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(data, indent=2, default=str)}],
                        "isError": False,
                    },
                }
            except (SimuloraError, ValueError, KeyError, TimeoutError) as error:
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "content": [{"type": "text", "text": str(error)}],
                        "isError": True,
                    },
                }
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def serve(self, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
        for line in stdin:
            raw = line.strip()
            if not raw:
                continue
            try:
                request = json.loads(raw)
            except json.JSONDecodeError as error:
                reply: dict[str, Any] | None = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {error.msg}"},
                }
            else:
                reply = self.handle(request)
            if reply is not None:
                stdout.write(json.dumps(reply) + "\n")
                stdout.flush()


def main() -> None:
    try:
        client = SimuloraClient.from_env()
    except ValueError as error:
        sys.stderr.write(f"simulora-mcp configuration error: {error}\n")
        sys.exit(2)
    with client:
        McpServer(client).serve()


if __name__ == "__main__":
    main()
