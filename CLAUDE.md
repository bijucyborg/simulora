# or-simul

Chat-first, open-source planning (OR-Tools) and simulation (SimPy). Apache-2.0.

## Rules

- **The AI never writes solver code.** It fills in a typed scenario; a solver pack in `backend/packs/<name>/` solves it.
- Each pack has `schema`, `validate`, `solve`, `simulate`, `verify`, `demo/`. `verify.py` must not import from `solve.py`.
- Every plan produced in a test goes through `verify`. When the simulation contradicts the plan, suspect the model first.
- Connector packages must be Apache-2.0; other dependencies must pass `scripts/check_licenses.py`. Never add an
  exception to `licenses/policy.toml` without reading the licence. Do not use dltHub "context" pages, toolkits or add-ons.
- Connectors expose allowlisted **read** actions only. The packages also contain create, update and delete actions.
- **Never log, return or store a raw connector error.** Odoo's contains the password. Pass on a cleaned message only.
- Demo data is invented. Do not copy from other repositories or name real organisations.
- Money is in integer cents, durations in minutes.

## Commands (from `backend/`)

- Set up: `uv sync` (prebuilt wheels only)
- Test: `.venv/bin/python -m pytest -q -n 2`
- Database tests run only when a PostgreSQL is given: `TEST_DB_PORT` and `TEST_DB_PASSWORD` (user `orsimul`).
- Lint: `.venv/bin/ruff check . ../tests ../scripts`
- Licences: `uv sync --no-dev && .venv/bin/python ../scripts/check_licenses.py --python --npm ../connectors/package-lock.json`

## Service (`backend/app/`)

- `compose.yaml`: postgres, migrate (one-shot), api, worker. The connector service is not in it yet.
- No sign-in yet; the API port is bound to 127.0.0.1. Keep it so until login exists.
- A run and its queue entry are written in one transaction (`jobs.submit`). Schema changes need an Alembic migration;
  a test compares the models with the migrations.

## Load planning limits

- The three stages (cartons, containers, departures) are optimised one after another, not together, and destinations
  are planned one at a time, most urgent first. A plan is good but not proven cheapest.
- A pallet layer holds one carton type. Pallets are stacked two high at most.
- Too many carton types to list every pallet stack: falls back to placing one layer at a time.

## Connector findings (`connectors/spike/read-odoo.mjs`)

- Prismatic's `dist/index.js` exposes plain `perform(context, params)` functions and needs no Prismatic platform.
  Its `connections` metadata has the labels and help text for building sign-in forms.
- `pagination: {}` must always be passed.
- `listRecords` returns every column (130 or so in Odoo). To choose columns, call `search_read` with the method fixed by
  our service: `rawRequest` for username/password, `rawHttpRequest` for API keys.
- API keys need Odoo 19 or later. Older versions use username/password over XML-RPC.
- Tested against real Odoo 18.0 and 19.0. No other connector has been run yet.
