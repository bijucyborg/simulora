# or-simul

Describe an operations problem in plain language and get a plan you can trust. Open source, Apache-2.0.

**Status: early development.** Shift planning and load planning work in the browser, with a chat assistant. There is
**no sign-in** yet, so the service only listens on this machine. Files and business systems cannot be connected yet.

## Run it

Needs Docker or Podman with Compose.

```sh
cp .env.example .env      # then set POSTGRES_PASSWORD (skip if you already have a .env)
docker compose up -d --build --wait
```

Open <http://localhost:8080>. The two worked examples need no AI model. Stop with `docker compose down`.
The API can be tried at <http://localhost:8080/docs>.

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
