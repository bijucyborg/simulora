<p align="center">
  <a href="https://github.com/bijucyborg/simulora/raw/main/docs/assets/simulora-demo.mp4" title="Watch the 2-minute Simulora demo video">
    <img src="docs/assets/demo-thumbnail.png" alt="Watch the Simulora demo — AI Planning. Zero Guesswork." width="100%" />
  </a>
</p>

<p align="center">
  <strong>The open-source, chat-first operations planning &amp; discrete-event simulation platform.</strong><br/>
  Powered by <strong>Google OR-Tools</strong> and <strong>SimPy</strong> — describe a problem in plain language and get a verified, stress-tested plan you can trust.
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache--2.0-f5cf2f?style=for-the-badge&labelColor=1b1b1b" alt="Apache-2.0 License"/></a>
  <a href="https://github.com/google/or-tools"><img src="https://img.shields.io/badge/Solver-Google%20OR--Tools-257de0?style=for-the-badge&labelColor=1b1b1b" alt="Google OR-Tools"/></a>
  <a href="https://simpy.readthedocs.io/"><img src="https://img.shields.io/badge/Simulation-SimPy-2f7d4f?style=for-the-badge&labelColor=1b1b1b" alt="SimPy"/></a>
  <img src="https://img.shields.io/badge/Python-3.12-3776ab?style=for-the-badge&labelColor=1b1b1b" alt="Python 3.12"/>
  <img src="https://img.shields.io/badge/UI-React%2019%20%2B%20Three.js-61dafb?style=for-the-badge&labelColor=1b1b1b" alt="React 19 + Three.js"/>
  <img src="https://img.shields.io/badge/Accessibility-WCAG%202.2%20AA-1b1b1b?style=for-the-badge&labelColor=f5cf2f" alt="WCAG 2.2 AA"/>
</p>

<p align="center">
  <a href="#-60-second-quickstart">Quickstart</a> &nbsp;·&nbsp;
  <a href="#-why-simulora">Why Simulora</a> &nbsp;·&nbsp;
  <a href="#-how-it-works">How It Works</a> &nbsp;·&nbsp;
  <a href="docs/user-guide.md">End-User Guide</a> &nbsp;·&nbsp;
  <a href="docs/admin-guide.md">Admin Guide</a> &nbsp;·&nbsp;
  <a href="docs/architecture.md">Architecture</a> &nbsp;·&nbsp;
  <a href="ROADMAP.md">Roadmap</a>
</p>

---

> **Status: Early Development (`v0.1.0`).** Shift planning, 3D pallet & container load planning, live ERP/database/file connectors, multi-tenant workspaces, OIDC SSO, and full auditability work end to end in the browser. See [ROADMAP.md](ROADMAP.md) for what is coming next.

---

## Why Simulora?

Operations teams—shift leads, warehouse supervisors, and logistics planners—usually face three frustrating choices:

| Capability | **Simulora** | Legacy Sim Suites (Simul8, AnyLogic) | Spreadsheets (Excel) | Generic AI Chatbots |
| :--- | :---: | :---: | :---: | :---: |
| **Plain-language problem setup** | ✅ Chat + editable forms | ❌ Drag-and-drop training required | ❌ Manual formulas | ✅ |
| **Mathematical optimization (OR-Tools)** | ✅ Multi-round CP-SAT | ⚠️ Add-on / custom scripting | ❌ Manual trial & error | ❌ Guesses |
| **Monte Carlo stress testing (SimPy)** | ✅ Guides solver automatically | ✅ Manual scenarios | ❌ Deterministic only | ❌ |
| **Independent zero-shared-code verifier** | ✅ Refuses any broken rule | ❌ | ❌ | ❌ |
| **Deterministic SHA-256 repeatability** | ✅ One-click re-run & verify | ⚠️ | ✅ | ❌ |
| **Zero-hallucination number grounding** | ✅ Flags assumed/unverified figures | N/A | N/A | ❌ Invents numbers |
| **Interactive 3D container/pallet loading** | ✅ Three.js + step slider | ⚠️ Separate tool | ❌ | ❌ |
| **Live read-only ERP / SQL / REST / OData** | ✅ Odoo, Postgres, MSSQL, REST, OData | ⚠️ Paid connectors | ❌ Manual exports | ❌ |
| **Self-hosted & Open Source** | ✅ **Apache-2.0** | ❌ $$$$ proprietary | ❌ Proprietary | ❌ Cloud-only |

---

## What Makes Simulora Different

### 1. The AI Never Writes Solver Code — Or Makes Up Numbers
The LLM only translates your plain-language request into typed, visible assumptions, runs Simulora's deterministic engines, and explains the outcome.
- **Provenance tracking (`provenance.py`):** Every value the user did *not* state is explicitly surfaced under *"Nobody gave me these values, so I filled them in"* and marked under **What it assumes**.
- **Numeric grounding (`grounding.py`):** Every figure in an assistant reply is verified against successful tool results or your own words—if a number doesn't match, it is rejected or flagged.
- **Air-gapped execution:** OR-Tools and SimPy run in a separate `worker` container that receives **zero AI API keys**.

### 2. Optimization Meets Monte Carlo Simulation (Closed Loop)
Most planners optimize for an imaginary world where nobody calls in sick and every truck arrives on time. Simulora closes the loop:
1. **Google OR-Tools** finds the lowest-cost plan that finishes the maximum possible demand.
2. **SimPy** replays that plan hundreds of times with random absences, variable processing times, and transit delays.
3. If reliability falls below your target (e.g., **80% on-time**), OR-Tools strategically adds capacity right where bottlenecks break—bounded by your cost buffer (e.g., **+10%**)—and SimPy selects the sturdiest plan using separate selection and reporting seeds.
4. An **independent verifier** (sharing zero code with the solver) checks every rule before anything is shown.

### 3. Radical Auditability & Cryptographic Repeatability
Every plan includes a **How it was worked out** tab showing every OR-Tools solve round, optimality gap, SimPy variable, verified constraint count, and automated self-test.
- **Deterministic work limits & fixed seeds:** Same input → identical plan on the same installation, proven with **SHA-256 fingerprints** (`input`, `result`, `code`) and a one-click **Make this plan again and compare** button.
- **Raw JSON inspection:** Planners and Admins can open **Show every call** (every prompt + tool call) and **Show the raw record** (complete solver parameters, OR-Tools logs, SimPy settings, and output).

### 4. Ready for Real Operations Floors
- **Shift & Workforce Planning:** Multi-skill rosters, station capacity, shift patterns, material shortages (`shortages.py` reports exact missing component counts), and one-click Excel export.
- **3D Load & Departure Planning:** Packs cartons onto pallets, stacks pallets into containers, books road/rail/sea departures, and renders an interactive **Three.js 3D loading guide** with a pallet-by-pallet and layer-by-layer slider + full keyboard/text accessibility (**WCAG 2.2 AA**).
- **Connect Your Live Systems (Read-Only):** Upload Excel/CSV or connect **Odoo ERP**, **PostgreSQL**, **SQL Server**, **REST**, and **OData** (SAP, Dynamics). An Integrator explicitly allowlists readable tables, PII fields are masked in sample previews, and **DuckDB** shapes data safely with parameterized steps—never raw LLM SQL.
- **Enterprise Multi-Tenancy Out of the Box:** Personal + Team workspaces enforced by **PostgreSQL Row-Level Security**, RBAC (`Viewer`, `Planner`, `Integrator`, `Admin`), **OpenID Connect SSO** (Microsoft Entra, Google, Okta, Keycloak), Argon2 passwords, and SSRF protection (`BLOCK_PRIVATE_NETWORKS=true`).

---

## How It Works

![Simulora System Architecture](docs/assets/architecture.svg)

---

## 🚀 1-Command Quickstart

**Prerequisites:** Docker (or Podman) with Compose.

```sh
git clone https://github.com/bijucyborg/simulora.git
cd simulora
./scripts/quickstart.sh            # auto-generates .env secrets, builds, starts, prints setup code
# Or pull prebuilt multi-arch GHCR images without building:
./scripts/quickstart.sh --prebuilt
```

Open **[http://localhost:8080](http://localhost:8080)** and create the first account with the printed setup code.
- **No AI key required to start:** Both built-in worked examples (*Shift planning* and *Load planning*) run locally without any LLM.
- **Interactive API docs:** [http://localhost:8080/docs](http://localhost:8080/docs).

### Convenience Scripts

```sh
scripts/quickstart.sh              # 1-command setup (auto-creates .env, starts stack, prints setup code)
scripts/quickstart.sh --prebuilt   # Pull prebuilt multi-arch GHCR images (amd64/arm64)
scripts/start.sh                   # Start Simulora (auto-starts Colima on macOS)
scripts/start.sh --examples        # Also start the live Odoo 18 + Workforce + TMS demo stack
scripts/stop.sh                    # Stop Simulora (keeps all data & resumes queued jobs next start)
scripts/backup.sh                  # Write a PostgreSQL backup to backups/simulora-<timestamp>.dump
```

---

## 🔌 Official MCP Server & Python SDK (`simulora-sdk`)

Give **any AI agent** (Claude Desktop, Cursor, Gemini CLI, LangGraph, ADK, n8n) access to verified OR-Tools + SimPy planning and simulation instead of letting it guess numbers:

1. In Simulora, open **API keys & MCP** in the sidebar and create a scoped **Planner** (or read-only **Viewer**) key.
2. Install the SDK & MCP CLI:

```sh
pip install ./sdk
```

3. Paste the pre-filled MCP JSON config shown in Simulora:

```json
{
  "mcpServers": {
    "simulora": {
      "command": "simulora-mcp",
      "env": {
        "SIMULORA_URL": "http://localhost:8080",
        "SIMULORA_WORKSPACE_ID": "<workspace-uuid>",
        "SIMULORA_API_KEY": "sim_..."
      }
    }
  }
}
```

See **[sdk/README.md](sdk/README.md)** for the full list of 10 MCP tools and Python SDK examples.

---

## 🏭 Try the Live ERP + Workforce + TMS Demo

Spin up a complete, connected factory & logistics sandbox with invented data:

```sh
docker compose -f compose.yaml -f compose.demo.yaml up -d --build
```

*(First start takes ~3 minutes while Odoo initializes; ready when `docker compose -f compose.yaml -f compose.demo.yaml logs example-data` ends with `"Example TMS - It works"`.)*

| Demo System | What Runs | Provides |
| :--- | :--- | :--- |
| **ERP** | Real **Odoo 18** at `http://localhost:8069` (`admin` / `admin`) | Sales orders, BOMs, stock levels, incoming POs, carton dimensions |
| **Workforce Planner** | Built-in REST mock service | Employees, skills, absences, shift patterns, work areas |
| **TMS** | Built-in REST mock service | Road/rail/sea departures, container availability, freight rates |

**4-Minute Walkthrough:**
1. **Plan the shifts:** 30 play kits cannot be finished on time—Simulora pinpoints the exact missing stock of *Building block sets* in Odoo.
2. **Fix inventory live in Odoo:** Set *Building block sets* stock to `180` (*Inventory → Products*), then click **From Example ERP → Read again and make a new version** in Simulora. Every order now finishes on time; open **Compare** to see the exact diff.
3. **Plan the shipments:** Generate a 3D load & departure plan for the same orders, rotate the container, step through loading order, and click a pallet to inspect carton layers.
4. **Ask the chat assistant:** *"Can we pack next week's orders with the parts and people we have? Check our systems."*

> **Warning:** Never store real company data in the demo Odoo instance.

---

## 🤖 Bring Your Own AI Model

Configure per-workspace models in the UI under **AI model** (or pass keys in `.env`). Powered by [Genkit](https://genkit.dev) (used strictly for chat—never for solving):

| Provider | Auth / Notes |
| :--- | :--- |
| **Google Gemini** | API key (e.g., `GEMINI_API_KEY`) |
| **Anthropic Claude** | API key (e.g., `ANTHROPIC_API_KEY`) |
| **OpenAI** | API key (e.g., `OPENAI_API_KEY`) |
| **Amazon Bedrock** | API key or host AWS IAM identity |
| **Google Cloud Vertex AI** | Host GCP Workload Identity / ADC |
| **Microsoft Foundry** | API key or host Azure Managed Identity |
| **Self-Hosted (Ollama, vLLM, LiteLLM)** | Any OpenAI-compatible server — keep 100% of data inside your network |

---

## 📚 Documentation

- **[End-User Guide](docs/user-guide.md)** — Plain-language chat, uploading files, refreshing connected systems, shift & 3D load views, comparing versions, verifying SHA-256 fingerprints, and Excel exports.
- **[Administrator & Operations Guide](docs/admin-guide.md)** — Production Docker deployment, Caddy & Nginx HTTPS reverse proxies, environment variables, PostgreSQL RLS security model, OIDC SSO setup (Entra/Google/Okta/Keycloak), SSRF protection, backups, upgrades, and lockout recovery.
- **[Architecture & Developer Guide](docs/architecture.md)** — Composable block engine (`flow`, `stock`, `people`, `rules`), OR-Tools ↔ SimPy feedback loop, independent verifier, zero-hallucination guardrails, local testing, and license compliance.
- **[Roadmap](ROADMAP.md)** — Upcoming features, blocks, connectors, and milestones.
- **[Contributing Guide](CONTRIBUTING.md)** — How to set up locally, run tests/linters, and submit pull requests.
- **[Security Policy](SECURITY.md)** — Responsible disclosure and deployment hardening checklist.

---

## 🤝 Contributing

We welcome contributions of all kinds—new domain packs, composable engine blocks, read-only connectors, UI accessibility improvements, benchmarks, and docs!

Please read **[CONTRIBUTING.md](CONTRIBUTING.md)** and our **[Code of Conduct](CODE_OF_CONDUCT.md)** to get started.

---

## 📄 License & Acknowledgements

Simulora is licensed under the **[Apache License, Version 2.0](LICENSE)**. See [NOTICE](NOTICE) for attribution notices.

Built on the shoulders of extraordinary open-source projects:
- **[Google OR-Tools](https://github.com/google/or-tools)** (Apache-2.0) — Combinatorial optimization & CP-SAT solver
- **[SimPy](https://gitlab.com/team-simpy/simpy)** (MIT) — Process-based discrete-event simulation
- **[DuckDB](https://duckdb.org/)** (MIT) — In-process analytical query engine for safe data shaping
- **[Genkit](https://genkit.dev/)** (Apache-2.0) — Multi-provider LLM orchestration
- **[Prismatic Components](https://github.com/prismatic-io/components)** (Apache-2.0) — Read-only ERP connector actions
- **[Three.js](https://threejs.org/) & [React Three Fiber](https://r3f.docs.pmnd.rs/)** (MIT) — Interactive 3D load visualization
- **[Atkinson Hyperlegible Next](https://www.brailleinstitute.org/freefont/)** (OFL-1.1) — High-legibility accessible typography

---

<p align="center">
  <strong>If Simulora saves your operations team from spreadsheet firefighting, give it a ⭐ on GitHub!</strong>
</p>
