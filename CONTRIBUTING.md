# Contributing to Simulora

Thank you for your interest in contributing to **Simulora**! Whether you are fixing a bug, adding a new composable block, building a read-only connector, improving accessibility, or sharpening the docs, we are glad you are here.

Please read our [Code of Conduct](CODE_OF_CONDUCT.md) and [Architecture Guide](docs/architecture.md) before opening a pull request.

---

## Core Engineering Principles

Simulora exists to give operations teams plans they can *trust*. Every contribution should uphold these invariants:

1. **The AI never writes solver code.** LLMs only populate typed schemas via tools. Optimization, simulation, and arithmetic live strictly in deterministic Python (`backend/engine/`, `backend/blocks/`, `backend/packs/`).
2. **Independent verification shares zero code with the solver.** `verify.py` must never import from `solve.py` or `contribute.py`. Every plan produced in a test must pass through `verify`.
3. **Deterministic repeatability.** Never let wall-clock time, set iteration order, or CPU core count decide a solver outcome. Use `make_solver()` with deterministic work limits and fixed random seeds.
4. **Blocks stay decoupled.** Blocks in `backend/blocks/` never import each other and `backend/engine/` never names a block (enforced by automated tests).
5. **Read-only connectors & sanitized errors.** Business system connectors expose allowlisted **read** actions only. Never log, return, or store raw connector or LLM provider errors.
6. **Strict license hygiene.** Runtime dependencies must pass `scripts/check_licenses.py` against `licenses/policy.toml`. Connector packages must be strictly `Apache-2.0`. Never add an exception to `licenses/policy.toml` without reviewing the license text.
7. **Precision units & invented demo data.** Store money in integer cents and durations in minutes. Never copy data from third-party repos or name real organisations in demo fixtures.
8. **Accessibility first.** Maintain WCAG 2.2 AA compliance: keyboard navigation, non-color indicators, text equivalents for 3D views, and reduced-motion support.

---

## Local Development Setup

### Prerequisites
- Python **3.12** and [`uv`](https://docs.astral.sh/uv/)
- Node.js **22+**
- Docker or Podman (optional, required for PostgreSQL RLS tests and full-stack e2e tests)

### 1. Backend

```sh
cd backend
uv sync
```

Run linters and tests:

```sh
.venv/bin/ruff check . ../tests ../scripts ../demo
.venv/bin/python -m pytest -q -n 2
```

To run the PostgreSQL and Row-Level Security tests locally:

```sh
docker run --rm -d --name simulora-test-pg \
  -e POSTGRES_USER=simulora -e POSTGRES_PASSWORD=ci-only \
  -p 5432:5432 postgres:17-alpine

TEST_DB_PORT=5432 TEST_DB_PASSWORD=ci-only .venv/bin/python -m pytest -q -n 2
```

### 2. Frontend (`web/`)

```sh
cd web
npm ci --ignore-scripts
npm test          # Vitest unit tests
npm run build     # TypeScript check + production bundle
npm run dev       # Dev server on http://localhost:5173
```

### 3. Connectors (`connectors/`)

```sh
cd connectors
npm ci --ignore-scripts
npm test
```

### 4. License Compliance Check

Run before submitting any PR that adds or updates Python or npm dependencies:

```sh
cd backend
uv sync --no-dev
.venv/bin/python ../scripts/check_licenses.py \
  --python \
  --npm ../connectors/package-lock.json \
  --npm ../web/package-lock.json
```

---

## Making Changes

### Database Migrations
Any SQLAlchemy model change in `backend/app/models.py` requires an Alembic migration in `backend/migrations/versions/`.
- Every new table with a `workspace_id` column **must** enable Row-Level Security (matching `_wall` in migration `0004_workspaces.py`) and be listed in `WALLED`.
- Every new API endpoint **must** declare its access type from `backend/app/access.py` and be listed in `tests/app/test_access.py`.

### Adding a New Block or Pack
- **Block:** Create a folder under `backend/blocks/<name>/` and register it in `backend/blocks/__init__.py`. The engine must require zero changes.
- **Pack:** Include `schema.py`, `validate.py`, `solve.py`, `simulate.py`, `verify.py`, `report.py`, `assumptions.py`, and `demo/`. Record checked rules and simulated variables in `packs/method.py`.

---

## Pull Request Checklist

- [ ] Code is clean, focused, and adheres to the Core Engineering Principles above.
- [ ] `ruff check` and `pytest` pass (including DB tests if touching `backend/app/` or migrations).
- [ ] `web` tests & `npm run build` pass (if touching `web/`).
- [ ] `connectors` tests pass (if touching `connectors/`).
- [ ] `scripts/check_licenses.py` passes if dependencies changed.
- [ ] Documentation (`docs/user-guide.md`, `docs/admin-guide.md`, `docs/architecture.md`) updated if user-facing or operational behavior changed.

---

## Getting Help

- Open a **GitHub Discussion** for architectural ideas, new pack proposals, or questions.
- Open a **GitHub Issue** using our templates for bug reports and feature requests.
- For security vulnerabilities, please follow **[SECURITY.md](SECURITY.md)** instead of opening a public issue.
