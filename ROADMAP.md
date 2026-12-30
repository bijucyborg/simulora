# Simulora Public Roadmap

Simulora's mission is to be the **zero-learning-curve, chat-first alternative to Simul8** — deterministic Google OR-Tools + SimPy + independent verification under the hood, with a plain-English guided experience for operations teams and an official **MCP Server + Python SDK** for AI agents.

---

## ✅ Shipped (`v0.1.0` – Phase 2)

- **Composable Block Engine (`backend/engine/`, `backend/blocks/`):** Decoupled `flow`, `stock`, `people`, and `rules` blocks with independent ledger verification.
- **Simulation-Guided Optimization Loop:** Multi-round Google OR-Tools CP-SAT planning steered by SimPy Monte Carlo stress tests (separate selection vs. reporting seeds).
- **Process & Queue Simulation Pack (Simul8 Alternative):** Multi-stage workflows with parallel branching routes, quality rework loops, absenteeism, breakdowns, OR-Tools workstation investment advisor, Monte Carlo percentiles, +0..+4 capacity frontier, **auto-generated SVG Process Flow diagram**, and interactive **Time Replay Scrubber** (WCAG 2.2 AA).
- **PDF / Word / Markdown Case-Study Upload in Chat:** Attach or drop `.pdf`, `.docx`, `.md`, `.xlsx`, or `.csv` files directly into any chat; Simulora extracts pages & tables locally (`pypdf` + stdlib XML) and builds verified simulations from them.
- **Shift Planning Pack:** Multi-skill staffing, station capacity, component shortage pinpointing, reliability buffering, and Excel export.
- **3D Load & Departure Planning Pack:** Carton-to-pallet, 3D pallet-to-container packing, multi-modal (road/rail/sea) departure booking, and interactive Three.js 3D loading viewer with WCAG 2.2 AA text equivalent.
- **Zero-Hallucination Chat Assistant:** Genkit multi-provider support (Gemini, Claude, OpenAI, Bedrock, Vertex, Foundry, Ollama/vLLM), provenance tracking, numeric grounding, and full JSON call/solver traces.
- **Live Read-Only Data Connectors:** Odoo 18/19 ERP, PostgreSQL, SQL Server, REST, and OData with Integrator allowlisting, PII masking, SSRF protection, and DuckDB safe shaping.
- **Enterprise Multi-Tenancy:** Personal & team workspaces enforced by PostgreSQL Row-Level Security, RBAC, Argon2 auth, one-time invite/reset links, and OpenID Connect SSO.
- **Cryptographic Determinism:** SHA-256 fingerprints (`input`, `result`, `code`) and one-click re-run verification.
- **Prebuilt Multi-Arch GHCR Workflow & 1-Command Quickstart:** Automated `linux/amd64` + `linux/arm64` GHCR publishing (`.github/workflows/release.yml`), `compose.quickstart.yaml`, and `scripts/quickstart.sh`.
- **Scoped Workspace API Keys, Official Python SDK & MCP Server (`sdk/`):** RLS-enforced Bearer API keys (`Planner` / `Viewer`) managed via **API keys & MCP**, typed `SimuloraClient`, and 10-tool `simulora-mcp` JSON-RPC server.

---

## 🎯 Next Up — Guided Multi-Choice Q&A Graduation (`v0.3.0`)

- **Graduate Guided Multi-Choice Q&A (`agent/guide.py`) onto Genkit:** Bring the trial 3-question guided modeling interview cleanly into the main chat assistant alongside plain-English starter templates (*Staffing & Shifts*, *Warehouse & 3D Loads*, *Waiting Lines & Service Desk*, *Factory Bottlenecks*).

---

## ⚙️ Phase 3 — Deep Shop-Floor Primitives & Unification (`v0.4.0+`)

- **Automatic Empirical Distribution Fitting:** Feed historical CSV/ERP timestamp logs (`arrived_at`, `started_at`, `finished_at`) to automatically fit arrival curves, service-time distributions, and breakdown rates—replacing manual guesses.
- **Real-World DES Primitives (Pure Deterministic OR-Tools + SimPy):**
  - Probabilistic branching, QC rework loops, and scrap/yield percentages.
  - Sequence/product changeover (setup) times and batching rules.
  - Finite queue buffers (`max_queue`) with upstream station blocking.
- **Unify Load Planning onto Composable Blocks:** Enable matched user data from any file, database, or API to drive shift, queue, and 3D load plans seamlessly.
- **Additional Packs & Connectors:** Vehicle Routing & Last-Mile Dispatch (OR-Tools Routing + SimPy), Multi-Echelon Safety Stock, and Kubernetes Helm chart.

---

## 💬 Shape the Roadmap

Have a use case, constraint block, or connector you want to see next?
- Open a [Feature Request](.github/ISSUE_TEMPLATE/feature_request.yml) or join the conversation in **GitHub Discussions**.
- Want to build a feature or connector yourself? Check out [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/architecture.md](docs/architecture.md).
