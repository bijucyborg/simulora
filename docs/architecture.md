# Simulora Architecture & Developer Guide

This document explains how Simulora's optimization engine, discrete-event simulation loop, independent verifier, zero-hallucination AI layer, and multi-tenant web stack fit together—and how to extend them.

---

## System Overview

![Simulora System Architecture](assets/architecture.svg)

### Five Architectural Invariants

1. **The AI never writes solver code.** The LLM fills in typed Pydantic scenario schemas via tools; deterministic Python code in `backend/engine/`, `backend/blocks/`, and `backend/packs/` performs all optimization, simulation, and arithmetic.
2. **Independent verification shares zero code with the solver.** Every pack and the block engine include a separate `verify.py` that must never import from `solve.py` or `contribute.py`. Every plan produced in production and in tests passes through `verify`.
3. **Same input → same plan (determinism).** Solvers use `make_solver()` with deterministic work-unit limits (`max_deterministic_time`) and fixed PRNG seeds rather than wall-clock deadlines. Each plan records SHA-256 fingerprints of its input, code, and result.
4. **Blocks never import each other.** Composable blocks (`flow`, `stock`, `people`, `rules`) communicate solely by *using* and *offering* resources under typed keys (e.g. `("minutes", step, day, shift)`). The engine balances them generically without knowing any block's name.
5. **Strict security & data boundaries.** Multi-tenancy is enforced by PostgreSQL Row-Level Security (`simulora_app`), the worker has no AI keys, connectors are strictly read-only, and data shaping uses parameterized DuckDB steps—never raw SQL from users or models.

---

## Repository Map

```text
simulora/
├── backend/
│   ├── engine/        # Generic block solver (OR-Tools), SimPy simulation loop, ledger verifier, checks
│   ├── blocks/        # Composable domain blocks: flow, stock, people, rules
│   ├── packs/         # Domain templates: shift_planning, load_planning, method recording, figure formatting
│   ├── sim/           # Core SimPy discrete-event process primitives
│   ├── agent/         # Genkit assistant, tools, provenance tracking, number grounding, data matching
│   ├── connect/       # Generic read-only connectors (Files, SQL, REST, OData), DuckDB shaper, SSRF guard, PII mask
│   ├── data/          # Business system adapters & record-to-scenario converters (Odoo, Workforce, TMS)
│   ├── model/         # Table-to-block and standalone queue model builder
│   ├── app/           # FastAPI API, RBAC/access, Argon2 auth, OIDC SSO, RLS DB sessions, PgQueuer worker, Excel export
│   └── migrations/    # Alembic migrations (0001–0008+)
├── connectors/        # Node.js 22 isolated connector service (Apache-2.0 Prismatic Odoo read-only actions)
├── web/               # React 19 + TypeScript + Vite + Three.js (@react-three/fiber) accessible SPA
├── demo/              # Seed scripts & mock workforce/TMS services for compose.demo.yaml
├── evals/             # Live end-to-end LLM evaluation harness
├── scripts/           # start.sh, stop.sh, backup.sh, check_licenses.py
├── licenses/          # SPDX license policy (policy.toml)
└── tests/             # Pytest suite (engine, blocks, packs, agent, connect, app, licenses)
```

---

## Deep Dive: The Optimize → Simulate → Verify Loop

### 1. Composable Block Engine (`backend/engine/` & `backend/blocks/`)
A planning problem consists of a time frame plus a set of registered blocks:
- **`people`** — workers, skills, availability, shift patterns, and paid cost.
- **`flow`** — multi-step production/kit routing, processing times, station capacities, and due dates.
- **`stock`** — initial inventory, incoming purchase orders, and material consumption.
- **`rules`** — operational constraints and reliability targets.

Each block implements `contribute.py` (declaring variables, constraints, resource offers/demands, and cost/robustness objectives) and an independent ledger verifier. Registering a new block in `backend/blocks/__init__.py` requires **zero changes** to `backend/engine/` (enforced by automated tests).

### 2. Multi-Round OR-Tools + SimPy Steering (`backend/engine/solve.py`)
1. **Round 1 — Maximize completion:** Finish as much demand on time as possible.
2. **Round 2 — Minimize cost:** Find the lowest-cost schedule that preserves maximum completion.
3. **Round 3 — Simulation-guided robustness (`Aims`):**
   - SimPy plays the candidate plan across many stochastic runs (random absences, variable task durations, supplier delays).
   - If the on-time probability falls below the target (e.g., 80%), OR-Tools adds targeted capacity where bottlenecks occurred—bounded by the cost buffer (e.g., +10%)—and SimPy evaluates the sturdier candidates.
   - **Zero overfitting:** Simulation seeds used to *choose* a plan are strictly disjoint from the runs used to *report* its final reliability percentage.

> **Why `interleave_search` with 1 worker?** Deliberate: deterministic CP-SAT search with `interleave_search` explores diverse strategies without getting trapped refining a single local solution and guarantees repeatability regardless of host core count.

### 3. Independent Verification & Self-Tests (`verify.py`, `engine/check.py`)
- `verify.py` replays every constraint using an independent `Ledger` without importing solver code.
- `engine/check.py` runs monotonicity, zero-disruption sanity, and aim-satisfaction checks on every shift plan and records verdicts in `method.tests`.
- `packs/method.py` records every solver call, rule count, simulation variable, tool version, and SHA-256 fingerprint (`input`, `result`, `code`).

### 4. Load Planning Pack (`backend/packs/load_planning/`)
Optimizes shipments across three linked stages:
1. **Carton-to-Pallet Packing (`pallets.py`, `patterns.py`):** Builds homogeneous carton layers onto pallets respecting weight and height limits.
2. **3D Container Packing (`containers.py`):** Places pallets (up to 2 high, honoring weight and front-to-back loading order) inside container dimensions, rendered interactively in `web/src/Scene.tsx` with React Three Fiber.
3. **Departure Booking & Simulation (`solve.py`, `simulate.py`):** Assigns containers to road, rail, and sea departures considering cutoffs, prices, capacity, and simulated transit delays.

---

## Deep Dive: Zero-Hallucination AI Assistant (`backend/agent/`)

- **Framework:** Runs on [Genkit](https://genkit.dev) (Python), supporting Google Gemini, Anthropic Claude, OpenAI, Amazon Bedrock, Google Vertex AI, Microsoft Foundry, and OpenAI-compatible servers.
- **Provenance Tracking (`provenance.py`):** Compares every parameter populated into a scenario against the user's messages. Any value not explicitly stated by the user is recorded in `scenarios.filled`, surfaced in chat, and highlighted in the UI.
- **Numeric Grounding (`grounding.py`):** Extracts numbers from every assistant reply and verifies each one appears either in a successful tool output or in the user's own input—re-prompting or flagging discrepancies automatically.
- **Safe Data Discovery (`matching.py`, `connect/shape.py`):** Uses a fixed vocabulary of parameterized DuckDB shaping steps (never raw LLM-generated SQL). Draft matches are held in `conversations.draft` until explicitly approved by the user, then saved in `data_sets` for repeatable refreshes.
- **Auditability:** `deps.steps` (written strictly by tools via `ctx.did`) powers "Under the hood"; `deps.raw` stores full prompts and tool I/O in a deferred database column accessible only to Planners and Admins.

---

## Local Development Workflow

### Prerequisites
- Python 3.12 + [`uv`](https://docs.astral.sh/uv/)
- Node.js 22+
- Docker (for PostgreSQL tests and full-stack runs)

### Backend Setup & Checks

```sh
cd backend
uv sync                                                              # prebuilt wheels only
.venv/bin/ruff check . ../tests ../scripts ../demo                   # lint
.venv/bin/python -m pytest -q -n 2                                   # unit & engine tests
```

To include PostgreSQL and RLS tests, point pytest at a local Postgres 17 instance:

```sh
TEST_DB_PORT=5432 TEST_DB_PASSWORD=ci-only .venv/bin/python -m pytest -q -n 2
```

### Frontend Setup & Checks

```sh
cd web
npm ci --ignore-scripts
npm test          # Vitest unit tests
npm run build     # TypeScript check + Vite production build
npm run dev       # Vite dev server on :5173 (proxies to running backend)
```

### Connectors Setup & Checks

```sh
cd connectors
npm ci --ignore-scripts
npm test
```

### License Compliance Check

Simulora enforces strict SPDX license hygiene across Python and npm dependencies (`licenses/policy.toml`):

```sh
cd backend
uv sync --no-dev
.venv/bin/python ../scripts/check_licenses.py \
  --python \
  --npm ../connectors/package-lock.json \
  --npm ../web/package-lock.json
```

All connector packages must be strictly `Apache-2.0`; runtime dependencies must use approved permissive licenses.
