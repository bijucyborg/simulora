"""Typed Python client for the Simulora REST & SSE API."""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Self

import httpx


class SimuloraError(RuntimeError):
    """Raised when the Simulora API returns an error or a run fails."""

    def __init__(self, message: str, status_code: int | None = None, detail: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.detail = detail


@dataclass(frozen=True)
class ChatReply:
    """Grounded reply from Simulora's chat assistant."""
    conversation_id: str
    text: str
    steps: list[str] = field(default_factory=list)
    assumed: list[str] = field(default_factory=list)
    unverified_numbers: list[str] = field(default_factory=list)
    ui_url: str = ""


class SimuloraClient:
    """Workspace-scoped client authenticated with a Simulora Bearer API key."""

    def __init__(
        self,
        url: str,
        workspace_id: str,
        api_key: str,
        *,
        timeout: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not url or not workspace_id or not api_key:
            raise ValueError("url, workspace_id, and api_key are required.")
        self.url = url.rstrip("/")
        self.workspace_id = str(workspace_id)
        self._ws = f"/api/workspaces/{self.workspace_id}"
        self._client = httpx.Client(
            base_url=self.url,
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
            timeout=timeout,
            transport=transport,
        )

    @classmethod
    def from_env(cls, *, timeout: float = 60.0) -> SimuloraClient:
        """Create a client from SIMULORA_URL, SIMULORA_WORKSPACE_ID, and SIMULORA_API_KEY."""
        url = os.environ.get("SIMULORA_URL", "http://localhost:8080")
        workspace_id = os.environ.get("SIMULORA_WORKSPACE_ID", "")
        api_key = os.environ.get("SIMULORA_API_KEY", "")
        if not workspace_id or not api_key:
            raise ValueError("Set SIMULORA_WORKSPACE_ID and SIMULORA_API_KEY in the environment.")
        return cls(url, workspace_id, api_key, timeout=timeout)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def ui_url(self, conversation_id: str | None = None) -> str:
        """Clickable browser link into this workspace (or a specific conversation)."""
        base = f"{self.url}/#/w/{self.workspace_id}"
        return f"{base}/c/{conversation_id}" if conversation_id else f"{base}/"

    def _raise_for_status(self, response: httpx.Response) -> None:
        if response.is_success:
            return
        try:
            body = response.json()
            detail = body.get("detail", body) if isinstance(body, dict) else body
        except ValueError:
            detail = response.text or response.reason_phrase
        message = detail if isinstance(detail, str) else json.dumps(detail)
        raise SimuloraError(message, status_code=response.status_code, detail=detail)

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self._client.request(method, path, **kwargs)
        self._raise_for_status(response)
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health/ready")

    def list_packs(self) -> list[dict[str, Any]]:
        return self._request("GET", f"{self._ws}/packs")

    def list_conversations(self) -> list[dict[str, Any]]:
        return self._request("GET", f"{self._ws}/conversations")

    def create_conversation(self) -> dict[str, Any]:
        return self._request("POST", f"{self._ws}/conversations")

    def get_conversation(self, conversation_id: str) -> dict[str, Any]:
        return self._request("GET", f"{self._ws}/conversations/{conversation_id}")

    def list_scenarios(self, conversation_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"{self._ws}/conversations/{conversation_id}/scenarios")

    def list_systems(self) -> list[dict[str, Any]]:
        return self._request("GET", f"{self._ws}/systems")

    def upload_file(self, source: str | Path | bytes, filename: str | None = None) -> dict[str, Any]:
        """Upload an Excel or CSV file into the workspace."""
        if isinstance(source, bytes):
            if not filename:
                raise ValueError("filename is required when uploading raw bytes.")
            content, name = source, filename
        else:
            path = Path(source)
            content, name = path.read_bytes(), filename or path.name
        return self._request(
            "POST",
            f"{self._ws}/files",
            params={"name": name},
            headers={"Content-Type": "application/octet-stream"},
            content=content,
        )

    def get_run(self, run_id: str) -> dict[str, Any]:
        return self._request("GET", f"{self._ws}/runs/{run_id}")

    def wait_for_run(self, run_id: str, *, timeout: float = 300.0, poll_interval: float = 1.5) -> dict[str, Any]:
        """Poll a planning run until it succeeds or fails."""
        deadline = time.monotonic() + timeout
        while True:
            run = self.get_run(run_id)
            status = run.get("status")
            if status == "succeeded":
                return run
            if status == "failed":
                raise SimuloraError(run.get("error") or "The planning run failed.", detail=run)
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Run {run_id} did not finish within {timeout:.0f}s (status: {status}).")
            time.sleep(poll_interval)

    def start_demo(self, pack: str, *, wait: bool = True, timeout: float = 300.0, poll_interval: float = 1.5) -> dict[str, Any]:
        """Start a worked example (shift_planning or load_planning) and optionally wait for its verified plan."""
        made = self._request("POST", f"{self._ws}/demos", json={"pack": pack})
        out: dict[str, Any] = {
            "conversation_id": made["conversation_id"],
            "scenario_id": made["scenario_id"],
            "ui_url": self.ui_url(made["conversation_id"]),
        }
        if wait:
            scenarios = self.list_scenarios(made["conversation_id"])
            run_id = scenarios[-1]["run"]["id"]
            out["run"] = self.wait_for_run(run_id, timeout=timeout, poll_interval=poll_interval)
        return out

    def run_scenario(
        self,
        pack: str,
        scenario: dict[str, Any] | None = None,
        *,
        wait: bool = True,
        timeout: float = 300.0,
        poll_interval: float = 1.5,
    ) -> dict[str, Any]:
        """Submit a typed scenario directly to OR-Tools + SimPy + independent verifier."""
        payload: dict[str, Any] = {"pack": pack}
        if scenario is not None:
            payload["scenario"] = scenario
        run = self._request("POST", f"{self._ws}/runs", json=payload)
        if wait:
            return self.wait_for_run(run["id"], timeout=timeout, poll_interval=poll_interval)
        return run

    def verify_plan(self, run_id: str) -> dict[str, Any]:
        """Re-run the independent rule verifier and SimPy replay on a stored plan."""
        return self._request("POST", f"{self._ws}/runs/{run_id}/check")

    def repeat_plan(self, run_id: str, *, wait: bool = True, timeout: float = 300.0, poll_interval: float = 1.5) -> dict[str, Any]:
        """Re-solve a plan from its saved input alone and compare SHA-256 fingerprints."""
        original = self.get_run(run_id)
        started = self._request("POST", f"{self._ws}/runs/{run_id}/repeat")
        repeat_id = started["run_id"]
        if not wait:
            return {"original_run_id": run_id, "repeat_run_id": repeat_id}
        repeated = self.wait_for_run(repeat_id, timeout=timeout, poll_interval=poll_interval)
        orig_fp = ((original.get("result") or {}).get("method") or {}).get("fingerprints") or {}
        rep_fp = ((repeated.get("result") or {}).get("method") or {}).get("fingerprints") or {}
        return {
            "original_run_id": run_id,
            "repeat_run_id": repeat_id,
            "identical": bool(orig_fp.get("result")) and orig_fp.get("result") == rep_fp.get("result"),
            "original_fingerprints": orig_fp,
            "repeat_fingerprints": rep_fp,
        }

    def compare_scenarios(self, first_scenario_id: str, second_scenario_id: str) -> dict[str, Any]:
        """Compare two scenario versions side by side."""
        return self._request("GET", f"{self._ws}/compare", params={"first": first_scenario_id, "second": second_scenario_id})

    def ask(self, text: str, *, conversation_id: str | None = None, timeout: float = 600.0) -> ChatReply:
        """Send a plain-language message to Simulora's grounded assistant and stream progress until completion."""
        cid = conversation_id or self.create_conversation()["id"]
        event_name: str | None = None
        steps: list[str] = []
        answer: dict[str, Any] | None = None
        with self._client.stream(
            "POST",
            f"{self._ws}/conversations/{cid}/messages",
            json={"text": text},
            timeout=timeout,
        ) as response:
            self._raise_for_status(response)
            for line in response.iter_lines():
                if line.startswith("event: "):
                    event_name = line[7:].strip()
                elif line.startswith("data: "):
                    payload = json.loads(line[6:])
                    if event_name == "progress":
                        steps.append(payload.get("text", ""))
                    elif event_name == "answer":
                        answer = payload
                    elif event_name == "error":
                        raise SimuloraError(payload.get("text", "The assistant could not complete this request."), detail=payload)
        if answer is None:
            raise SimuloraError("The chat stream ended without an answer.")
        return ChatReply(
            conversation_id=cid,
            text=answer.get("text", ""),
            steps=steps,
            assumed=answer.get("assumed") or [],
            unverified_numbers=answer.get("unverified_numbers") or [],
            ui_url=self.ui_url(cid),
        )
