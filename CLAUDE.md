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
- Lint: `.venv/bin/ruff check . ../tests ../scripts ../demo`
- Licences: `uv sync --no-dev && .venv/bin/python ../scripts/check_licenses.py --python --npm ../connectors/package-lock.json --npm ../web/package-lock.json`

## Service (`backend/app/`)

- `compose.yaml`: postgres, migrate (one-shot), api, worker, connectors. `compose.demo.yaml` adds the example systems.
- No sign-in yet; the API port is bound to 127.0.0.1. Keep it so until login exists.
- A run and its queue entry are written in one transaction (`jobs.submit`). Schema changes need an Alembic migration;
  a test compares the models with the migrations.

- `scenarios.py` changes, plans and compares scenarios for both the assistant and the interface. Keep them on one path.

## Interface (`web/`)

- React, TypeScript and Vite. `PRODUCT.md` says who it is for. The Dockerfile builds it and the API serves it.
- Develop: `npm run dev` (port 5173, uses the running stack). Check: `npm test`, `npm run build`, and `npm run e2e`
  against the running stack. The browser tests need Chrome, and leave demo conversations behind in its database.
- Editable fields come from each pack's `assumptions.py`; `units.ts` converts units. A test checks every path.
- Figures must read the same in chat and on screen: `units.ts` rounds a half to the even number, as Python does.
- An effect must not return the result of `scrollIntoView`: newer Chrome returns a promise there and React crashes.
- Colours in `colours.ts` are in a validated order for colour-blind readers. Do not reorder or add to them.

## Assistant (`backend/agent/`)

- `assistant.py` has the instructions and tools; `providers.py` builds the customer's model; `paths.py` edits scenarios.
- `grounding.py` checks that every number in a reply occurs in a successful tool result or in the user's own words, and
  sends the reply back if not. Do not count other history as a source: corrections repeat the invented numbers.
- Tools do the arithmetic. A new key figure belongs in the pack's `report.py`, formatted by `packs/figures.py`.
- A scenario that has been planned is never changed; `update_scenario` copies it.
- Never pass on or log the text of a provider error (`explain_error`). A stored key is never used for another
  provider or address (`app/chat.py`, `_key_for`).
- Live check against the running stack: `backend/.venv/bin/python evals/run.py [case ...]`. It costs a few cents and
  checks the scenarios only, so read the answers too. Only Gemini has been tried live.

## Business systems (`backend/data/`, `connectors/src/`, `demo/`)

- `connectors/src/odoo.js` lists the only data sets that can be read. It passes on errors as a few fixed words.
- `sources.py`: kinds of systems, reading, field mapping for REST systems. `convert.py`: records to scenarios, no network.
- Every record left out, changed or assumed must be mentioned in the notes. Do not map fields that are not needed, such
  as the reason for an absence.
- A stored password is only used for the same address, database and user (`app/systems.py`, `_complete`).
- Links between systems: ERP work centre code = work area code; ERP contact reference = TMS destination code.
- `demo/systems.py` stands in for a workforce planner and a TMS. Always say so when showing it. Only Odoo 18 with a
  password has been run for this; the path for API keys (Odoo 19) is written but not tested here.
- Purchased parts are taken when a kit is started. `shortages.py` gives the exact number missing.
- The load plan does not know that the shift plan may finish fewer kits.
- Tests use `tests/data/*.json`, recorded from the example. `web/e2e/systems.spec.ts` needs the example running.

## Shift planning noise (top open issue)

- The search stops at its time limit. In the container (2 CPUs), planning one scenario twice gave costs within about 3%
  but on-time chances up to about 40 percentage points apart. A what-if can therefore look better or worse by luck.
- Fix to try: build several rosters of similar cost, simulate each, keep the best, and report it with a new seed.
- The simulation follows who is on shift, not the planned order of work, so moving work earlier changes nothing.
  The third solve stage therefore brings people in earlier (5% to 25% on time at 10% spare time).
- Measure in the container, not on a faster machine, and repeat each case. Then update `COMPARISON_NOTE` in `report.py`.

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
