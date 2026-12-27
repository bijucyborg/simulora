# or-simul

Describe an operations problem in plain language and get a plan you can trust. Open source, Apache-2.0.

**Status: early development.** Shift planning and load planning run as a local service with a chat assistant,
reachable through its API. There is no web interface yet, and **no sign-in**: the service only listens on this machine.

## Run it

Needs Docker or Podman with Compose.

```sh
cp .env.example .env      # then set POSTGRES_PASSWORD (skip if you already have a .env)
docker compose up -d --build --wait
```

Open <http://localhost:8080/docs> to try the API. `POST /api/runs` with `{"pack": "load_planning"}` or
`{"pack": "shift_planning"}` plans the demo; `GET /api/runs/{id}` returns the result. Stop with `docker compose down`.

### AI model

The assistant uses your own model. Put `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` in `.env`, or save a model with
`PUT /api/model`: Google, Anthropic, OpenAI, Bedrock, Vertex, Foundry, or any OpenAI-compatible server such as Ollama.
`POST /api/model/test` checks that it works. Only Google's API has been tried live so far.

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
