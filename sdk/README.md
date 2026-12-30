# Simulora Python SDK & Official MCP Server (`simulora-sdk`)

Connect **any AI agent** (Claude Desktop, Cursor, Gemini CLI, LangGraph, ADK, n8n) or Python workflow to **Simulora**'s verified Google OR-Tools + SimPy planning and simulation engine.

- **Zero hallucinated math:** Agents submit typed scenarios or plain-language questions; Simulora optimizes, simulates, verifies every rule independently, and returns SHA-256 fingerprints + clickable UI deep links.
- **Scoped & safe:** Authenticates via revocable, workspace-scoped Bearer API keys (`Planner` or `Viewer`) enforced by PostgreSQL Row-Level Security.

---

## Install

```sh
pip install ./sdk
# or with uv:
uv pip install ./sdk
```

---

## 1. Create a Workspace API Key

1. Open Simulora in your browser as a workspace **Admin** (works in both Personal and Team workspaces).
2. Click **API keys & MCP** in the bottom-left sidebar.
3. Create a **Planner** (or read-only **Viewer**) key and copy the ready-to-paste MCP configuration snippet.

---

## 2. Configure Any MCP Client

Add Simulora to your MCP client configuration (e.g. Claude Desktop, Cursor, or Antigravity):

```json
{
  "mcpServers": {
    "simulora": {
      "command": "simulora-mcp",
      "env": {
        "SIMULORA_URL": "http://localhost:8080",
        "SIMULORA_WORKSPACE_ID": "<your-workspace-uuid>",
        "SIMULORA_API_KEY": "sim_..."
      }
    }
  }
}
```

### Exposed MCP Tools

| Tool | Description |
| :--- | :--- |
| `simulora_list_packs` | List available planning packs (`shift_planning`, `load_planning`). |
| `simulora_run_demo` | Run a Shift or 3D Load Planning worked example (no server AI key needed). |
| `simulora_run_scenario` | Submit a typed scenario to OR-Tools + SimPy + independent verifier. |
| `simulora_get_run` | Fetch verified figures, SimPy reliability, and SHA-256 fingerprints. |
| `simulora_verify_plan` | Re-run the independent zero-shared-code verifier and SimPy replay. |
| `simulora_repeat_plan` | Re-solve from input alone and compare SHA-256 fingerprints for repeatability. |
| `simulora_compare_scenarios` | Compare two scenario versions side by side. |
| `simulora_list_systems` | List connected read-only business systems and uploaded files. |
| `simulora_list_conversations` | List conversations in the workspace. |
| `simulora_ask` | Ask Simulora's zero-hallucination assistant a plain-language what-if question. |

---

## 3. Use the Python SDK Directly

```python
from simulora_sdk import SimuloraClient

with SimuloraClient.from_env() as client:
    # Run the shift planning worked example (OR-Tools + SimPy + verifier)
    demo = client.start_demo("shift_planning")
    run_id = demo["run"]["id"]
    print("Inspect in browser:", demo["ui_url"])
    print("Verified figures:", demo["run"]["result"]["figures"])

    # Independently verify every constraint
    check = client.verify_plan(run_id)
    assert check["broken"] == 0 and check["same"] is True

    # Prove cryptographic determinism (SHA-256)
    repeat = client.repeat_plan(run_id)
    assert repeat["identical"] is True
```
