# Simulora

Chat-first, open-source planning (OR-Tools) and simulation (SimPy). Apache-2.0.

## Rules

- **The AI never writes solver code.** It fills in a typed scenario; the block engine or a pack in `backend/packs/<name>/` solves it.
- Each pack has `schema`, `validate`, `solve`, `simulate`, `verify`, `demo/`. `verify.py` must not import from `solve.py`.
- Every plan produced in a test goes through `verify`. When the simulation contradicts the plan, suspect the model first.
- Connector packages must be Apache-2.0; other dependencies must pass `scripts/check_licenses.py`. Never add an
  exception to `licenses/policy.toml` without reading the licence.
- Connectors expose allowlisted **read** actions only. The packages also contain create, update and delete actions.
- **Never log, return or store a raw connector error.** Odoo's contains the password. Pass on a cleaned message only.
- Demo data is invented. Do not copy from other repositories or name real organisations.
- Money is in integer cents, durations in minutes.

## Commands (from `backend/`)

- Set up: `uv sync` (prebuilt wheels only)
- Test: `.venv/bin/python -m pytest -q -n 2`
- Database tests run only when a PostgreSQL is given: `TEST_DB_PORT` and `TEST_DB_PASSWORD` (user `simulora`).
- Lint: `.venv/bin/ruff check . ../tests ../scripts ../demo`
- Licences: `uv sync --no-dev && .venv/bin/python ../scripts/check_licenses.py --python --npm ../connectors/package-lock.json --npm ../web/package-lock.json`

## Block engine (`backend/engine/`, `backend/blocks/`)

- A problem is a time frame plus blocks: `flow`, `stock`, `people`, `rules`. To add one, register it in `blocks/__init__.py`;
  the engine must need no change and names no block (a test checks this). Blocks do not import each other: they *use* and *offer*
  amounts under keys such as `("minutes", step, day, shift)`, and the engine balances them. `verify.py` does the same with a
  `Ledger` and must not import `contribute.py`.
- `solve.py`: finish as much as possible, then the lowest cost, then sturdier plans chosen by simulation (`Aims`). Goals for that
  last step go into `b.later`, because they slow down the first two. Runs used for choosing are never the ones reported.
- The same input must give the same plan. Solvers come from `make_solver`, which stops after an amount of work; never let the
  clock, set order or the number of processors decide anything. `time_limit` is that amount, roughly in seconds. A Mac and the
  container give different plans. `test_repeatable.py` plans in two processes at once.
- One worker with `interleave_search` is deliberate: without it the search only refines one plan and gets stuck.
- Colima on an Intel Mac reads the clock 70 times slower than normal (`hpet`), which slows the solver there about four times.
- The chance that a plan holds rises steeply with its cost. Aiming for a chance and letting the cost vary keeps repeats close;
  a fixed budget makes the chance swing. Measure in the container (2 CPUs), several times.
- `packs/shift_planning/` is a template on top: `convert.py` translates. Its own `verify` and `simulate` stay until step 6 of the
  plan as a second opinion, and because stored plans must simulate to exactly the same result.
- `Settings.follow_plan`: work is done in the order of the plan. Off for shift planning, whose stored plans must replay identically.
- `engine/check.py` tests every shift plan; `engine/standalone.py` answers queue questions without a plan.

## Service (`backend/app/`)

- Every endpoint declares who may use it with a type from `access.py`, and `tests/app/test_access.py` lists them by hand.
  Workspace endpoints take `at: Viewer | Planner | Connector | Admin` and use `at.sessions` and `at.find` only.
- The service signs in to PostgreSQL as `simulora_app`. Row-level security shows it one workspace at a time; a new table
  with a `workspace_id` needs a policy (`_wall` in migration 0004) and an entry in `WALLED`.
- Links, sessions and passwords are stored as hashes. Company accounts are matched by issuer and subject, never by email.
- The API port stays bound to 127.0.0.1: there is no https here.
- Everyone has a personal workspace (`auth.add_person`); it refuses members (`workspaces._for_a_team`). Only the owner may
  make new-password links for others, because such a link opens that person's personal workspace.
- `packs/method.py` records how a plan was made. Solver calls go through `run_solver`. A new rule in `verify` also needs a
  line in `checked`, and anything new the simulation varies needs one in `varied`.
- A run and its queue entry are written in one transaction (`jobs.submit`). Schema changes need an Alembic migration;
  a test compares the models with the migrations.

- `scenarios.py` changes, plans and compares scenarios for both the assistant and the interface. Keep them on one path.

## Assistant (`backend/agent/`)

- Runs on Genkit (Python beta, so pinned to one minor version). An exception in a tool ends the turn: raise `Problem` to let
  the model correct itself. Genkit logs provider errors, so `providers.py` silences its logger before importing it.
- `deps.steps` is what people see as "How I got this answer". Tools write it (`ctx.did`), never the model.
- `deps.raw` holds every model request and tool call as it was ("Show every call"), saved in `conversations.records`. Only
  Planners and Admins may open it, as results can contain business data. `runs.record` holds solver settings and logs. Both
  columns are `deferred`: read them only in their own endpoints. Fingerprints are in `packs/method.py`.
- The assistant must not invent data. `provenance.py` compares every value with the user's own words: values nobody gave are
  stored in `scenarios.filled` and marked in the chat and under "What it assumes". Made-up names of people are refused, and
  numbered people ("Person 1") are only accepted after an `ask_user` about people. Keep this in code, not only in the instructions.
- `use_people_from_system` reads people from a workforce planner without an ERP. Nothing checks labour law; never let it say so.
- `ask_user` pauses the turn; the next message answers it. The history is only ever added to.
- Tests use `tests/scripted.py` as the model. `guide.py` and `evals/trial.py` still use Pydantic AI, a development dependency.
- `grounding.py` checks that every number in a reply occurs in a successful tool result or in the user's own words, and
  sends the reply back if not. Do not count other history as a source: corrections repeat the invented numbers.
- Tools do the arithmetic. A new key figure belongs in the pack's `report.py`, formatted by `packs/figures.py`.
- A scenario that has been planned is never changed; `update_scenario` copies it.
- Never pass on or log the text of a provider error (`explain_error`). A stored key is never used for another
  provider or address (`app/chat.py`, `_key_for`).
- Live check against the running stack: `backend/.venv/bin/python evals/run.py [case ...]`, with `SIMULORA_EMAIL` and
  `SIMULORA_PASSWORD`. Run one or two cases at most. It costs a few cents and
  checks the scenarios only, so read the answers too. Only Gemini has been tried live.

## Business systems (`backend/data/`, `connectors/src/`, `demo/`)

- `connectors/src/odoo.js` lists the only data sets that can be read. It passes on errors as a few fixed words.
- `sources.py`: kinds of systems, reading, field mapping for REST systems. `convert.py`: records to scenarios, no network.
- Every record left out, changed or assumed must be mentioned in the notes. Do not map fields that are not needed, such
  as the reason for an absence.
- A stored password is only used for the same address, database and user (`app/systems.py`, `_complete`).
- Links between systems: ERP work centre code = work area code; ERP contact reference = TMS destination code.
- `sources.py` also holds the settings and kinds of all connections.
- `demo/systems.py` stands in for a workforce planner and a TMS. Always say so when showing it. Only Odoo 18 with a
  password has been run for this; the path for API keys (Odoo 19) is written but not tested here.
- Purchased parts are taken when a kit is started. `shortages.py` gives the exact number missing.
- The load plan does not know that the shift plan may finish fewer kits.
- Tests use `tests/data/*.json`, recorded from the example. `web/e2e/systems.spec.ts` needs the example running.

## Connections (`backend/connect/`, `backend/app/connections.py`, `backend/agent/matching.py`)

- Every connection offers the same: `collections`, `count`, `fields`, `rows`. `connect/` and `model/tables.py` must not name any
  system, record type or example; a test checks this. A new kind needs an entry in `KINDS` and in `connections.connect`.
- Every web request goes through `net.web_client`, which connects to the address it checked; databases use `net.look_up` likewise.
  Redirects are not followed, and a next page on another address is refused. Say so when a list is incomplete; never pass it on.
- People and the assistant never write queries. `connect/shape.py` turns a fixed list of steps into DuckDB queries.
  Values are always parameters, never query text.
- The assistant sees a system only through `connections.limited`: what an Integrator ticked (`systems.readable`). `choose.py` only
  suggests. Uploaded files and listed paths need no choice. Another address or account clears the choice.
- `connect/mask.py` hides names and private details in examples, by field name, so it can miss some.
- What was matched is kept in `conversations.draft`. `build_from_data` refuses until the user has seen it (`ask_user` about "data").
  After that it is saved in `data_sets` and used again without searching. "Under the hood" is written by `explain.py`, not the model.
- A file with the same name replaces the old one, so that saved matches read the new content.
- Matched data can only become a shift plan so far. The fixed readers in `data/` stay until load planning is made of blocks (step 6).
- Database tests also want `TEST_MSSQL_PORT` (SQL Server 2022, `sa` / `Test-pass-1`).

## From a prompt to a tested simulation (trial; `backend/model/`, `backend/agent/guide.py`)

- `agent/guide.py` is the trial and is not part of the service. Queues (`queue_model`) are not wired into the service yet.
- `model/build.py` turns business tables into blocks or into a stand-alone simulation.
- Gemini refuses tool schemas with many limits; `_lighter` removes them and our own validation enforces them.
- Live trial: `backend/.venv/bin/python evals/trial.py [vans|kits|workshop|desk]`. `kits` needs the example systems and
  `PORT=8101 node connectors/src/server.js` with `CONNECTOR_URL=http://127.0.0.1:8101`; it takes about 6 minutes.
