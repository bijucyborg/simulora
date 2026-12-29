# or-simul

Describe an operations problem in plain language and get a plan you can trust. Open source, Apache-2.0.

**Status: early development.** Shift planning and load planning work in the browser, with a chat assistant. People sign
in, and work in workspaces with roles. The service only listens on this machine: see "Hosting". The assistant can find what it needs in
Excel and CSV files, Odoo, PostgreSQL, SQL Server, and REST and OData services.

## Run it

Needs Docker or Podman with Compose.

```sh
cp .env.example .env      # then set POSTGRES_PASSWORD, APP_DB_PASSWORD and SECRET_KEY (skip if you already have a .env)
docker compose up -d --build --wait
docker compose logs api | grep "setup code"
```

Open <http://localhost:8080> and create the first account with the setup code. It works once. The two worked examples need no AI model.
The API can be tried at <http://localhost:8080/docs>.

### Start and stop

```sh
scripts/start.sh             # the app
scripts/start.sh --examples  # also the example systems described below; they use over 1 GB more memory
scripts/stop.sh              # stop everything of or-simul; all data is kept
```

On a Mac with Colima, `start.sh` also starts Colima, and `stop.sh` stops it unless other containers are running in it.
`scripts/stop.sh --all` stops Colima and those containers too. After changing the code, build with `docker compose build`.

### Example with connected systems

```sh
docker compose -f compose.yaml -f compose.demo.yaml up -d --build
```

This adds three systems with invented data and connects them. The first start takes about three minutes; it is ready
when `docker compose -f compose.yaml -f compose.demo.yaml logs example-data` ends with "Example TMS - It works".

| System | What it is | Used for |
|---|---|---|
| ERP | A real Odoo 18, <http://localhost:8069> (user `admin`, password `admin`) | Orders, kit contents, stock, incoming parts, carton sizes |
| Workforce planner | A stand-in, not a real product | People, skills, absences, shifts, places |
| TMS | A stand-in, not a real product | Departures, free space, prices |

Things to show:

1. **Plan the shifts.** 30 play kits cannot be finished: the ERP has too few building block sets.
2. In Odoo, set the stock of "Building block sets" to 180 (Inventory, Products). Then open "From Example ERP" above the
   plan and choose "Read again". The new version finishes every order, and "Compare" shows the difference.
3. **Plan the shipments** for the same orders with the departures of the TMS.
4. Ask in the chat: "Can we pack next week's orders with the parts and people we have? Check our systems."

The dates are always next week. Start `example-data` again to move them:
`docker compose -f compose.yaml -f compose.demo.yaml up example-data`. Never use this Odoo for real data.

### Your own data

Upload a file in the chat or on "Your systems", or connect a system there. Then say what you need. The assistant looks for the
data, says what it found, and plans after you confirm. The next plan reads fresh data in the same way without asking.

- Data is only read, never changed. Use an account that can only read.
- After connecting a system, choose what the assistant may read. It sees field names and a few example values, with names of
  people and private details hidden where the field name gives them away. These examples go to the AI model you chose.
- Data found this way becomes a shift plan. Shipments still need the ERP and the TMS of the example above.
- If you host this for others, set `BLOCK_PRIVATE_NETWORKS=true`, so that nobody can reach your internal network through it.

### People, workspaces and roles

Everyone has a personal workspace that nobody else can open, not even the owner of the installation. Admins of a team
workspace can create more of them for other teams. Plans, chats, connections and the AI model belong to one workspace. An admin invites people under "Members" with a link
that works once; no mail server is needed. The same page makes links for forgotten passwords.

| Role | May |
|---|---|
| Viewer | See plans and chats, download them |
| Planner | Also chat, make and change plans, upload files, read data from connected systems |
| Integrator | See plans, upload files, connect business systems and choose what may be read |
| Admin | Everything, including members and the AI model |

The first account owns the installation: it can also set up company sign-in (OpenID Connect) under
its name. If the owner is locked out: `docker compose exec api python -m app.auth reset owner@example.org`.

### AI model

The chat uses your own model. Set it up under "AI model" in the browser, or put `GEMINI_API_KEY` or
`ANTHROPIC_API_KEY` in `.env`. Supported: Google, Anthropic, OpenAI, Bedrock, Vertex, Foundry, or any OpenAI-compatible server such as Ollama.
Only Google's API has been tried live so far. The exchange with the model runs on [Genkit](https://genkit.dev), whose Python
edition is a beta. Genkit is not involved in planning.

### How a plan is made, and how to check it

The AI model never makes a plan. It fills in assumptions, starts the programs below and explains the outcome.

1. [OR-Tools](https://github.com/google/or-tools) (Google, Apache 2.0) searches for the plan.
2. A separate check, which shares no code with the search, refuses any plan that breaks a rule.
3. [SimPy](https://gitlab.com/team-simpy/simpy) (MIT) plays the plan through many times with absences, delays and varying work times.
4. For shifts, the simulation also chooses: OR-Tools starts from the cheapest plan and adds people where the simulation shows that
   things go wrong, until everything is on time in 80% of the runs or 10% has been added to the cost. Both limits are assumptions
   you can change.
5. Every shift plan is tested: does more work ever leave less undone, does the plan work when nothing goes wrong, and did it
   reach its aim? What did not pass is said.

They run in the `worker`, which gets no AI key; the worked examples need no AI model at all. Every plan has a tab "How it was
worked out" with what really ran, and a button that checks the stored plan again. Every answer in the chat lists the steps behind it.

**Look at the raw data.** "Show every call" under an answer (Planners and Admins) shows the instructions the AI model was given, each
of its requests, and each tool call with its exact arguments and result. "Show the raw record" with a plan shows the complete input,
the settings and log of every OR-Tools call, the simulation and the plan. Both can be downloaded as JSON.

**Same input, same plan.** The solver stops after a fixed amount of work, not after a time, and all random numbers are fixed. So the
same input gives the same plan on the same installation, even when it is busy. "Make this plan again and compare" checks this with
fingerprints (SHA-256). A plan can come out differently after an update or on another kind of computer. The AI model in the chat is
not repeatable: asked twice, it may fill in other assumptions. That is why each plan shows its input.

The model receives your messages and the parts of scenarios and results needed to answer, including names in them.

## Hosting

Put a proxy with https in front, set `PUBLIC_URL` to the https address, and keep the port of the service closed to other
machines. Passwords and sign-in cookies must not travel without https.

## Upgrade

Coming from a version without sign-in, first add `APP_DB_PASSWORD` to `.env` (see `.env.example`). Everything you had is
then in "Team workspace" (called "My workspace" before), and the log shows a setup code for the first account.

```sh
./scripts/backup.sh       # writes backups/orsimul-<time>.dump
git pull
docker compose up -d --build --wait   # migrates the database, then restarts
```

To restore a backup into an empty database, then start the service again so that it gets its rights back:
`docker compose exec -T postgres pg_restore -U orsimul -d orsimul --clean --if-exists --no-acl < backups/<file>`
`docker compose up -d --wait`

See `CLAUDE.md` for the development commands.
