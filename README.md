# or-simul

Describe an operations problem in plain language and get a plan you can trust. Open source, Apache-2.0.

**Status: early development.** Shift planning and load planning work in the browser, with a chat assistant. There is
**no sign-in** yet, so the service only listens on this machine. An ERP (Odoo) can be connected, and a workforce
planner and a TMS through their REST interfaces. Files cannot be uploaded yet.

## Run it

Needs Docker or Podman with Compose.

```sh
cp .env.example .env      # then set POSTGRES_PASSWORD (skip if you already have a .env)
docker compose up -d --build --wait
```

Open <http://localhost:8080>. The two worked examples need no AI model. Stop with `docker compose down`.
The API can be tried at <http://localhost:8080/docs>.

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

### AI model

The chat uses your own model. Set it up under "AI model" in the browser, or put `GEMINI_API_KEY` or
`ANTHROPIC_API_KEY` in `.env`. Supported: Google, Anthropic, OpenAI, Bedrock, Vertex, Foundry, or any OpenAI-compatible server such as Ollama.
Only Google's API has been tried live so far.

The model receives your messages and the parts of scenarios and results needed to answer, including names in them.

## Upgrade

```sh
./scripts/backup.sh       # writes backups/orsimul-<time>.dump
git pull
docker compose up -d --build --wait   # migrates the database, then restarts
```

To restore a backup into an empty database:
`docker compose exec -T postgres pg_restore -U orsimul -d orsimul --clean --if-exists < backups/<file>`

See `CLAUDE.md` for the development commands.
